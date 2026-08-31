import type { Provider } from "./capture.js";

export type RolloutPercent = 1 | 5 | 25 | 100;

export interface BoundedConfigPatch {
  readonly model?: string;
  readonly reasoningEffort?: string;
  readonly maxTokens?: number;
}

export interface DeploymentPolicy {
  readonly id: string;
  readonly provider: Provider;
  readonly callSiteId: string;
  readonly sourceConfigId: string;
  readonly rolloutPercent: RolloutPercent;
  readonly patch: BoundedConfigPatch;
}

export interface ConfigIdentity {
  readonly systemHash: string;
  readonly toolsHash: string;
  readonly paramsHash: string;
  readonly configId: string;
}

/**
 * One arm of a comparison: the variant name, and a bounded patch that serves it.
 * An EMPTY patch is legal and means the incumbent — serve the host's own body. That
 * is not the same as no arm, and the difference is why `AppliedArm` exists.
 */
export interface ExperimentArm {
  readonly variant: string;
  readonly patch: BoundedConfigPatch;
}

export interface ExperimentPolicy {
  readonly experimentId: string;
  /**
   * When present, ONLY a request bearing this token may be served an arm. An
   * experiment id is not a secret — it appears in reports — so a token-scoped policy
   * must not also unlock on the id, or anyone who read one could serve themselves a
   * candidate configuration.
   */
  readonly jobToken?: string;
  readonly provider: Provider;
  readonly callSiteId: string;
  /**
   * The model the arms replace — the call site actually under test.
   *
   * A harness makes calls that are NOT that call site: promptfoo's `llm-rubric` grader
   * runs through the same SDK, the same base-url env var and so the same gateway.
   * Without this gate a candidate patch would land on the JUDGE as well, changing how
   * outputs are scored rather than what produced them, and the run would look healthy
   * while measuring nothing.
   */
  readonly sourceModel?: string;
  readonly arms: readonly ExperimentArm[];
}

/**
 * What actually happened to a request that stamped an arm.
 *
 * `applied: false` is the important state. If a candidate arm cannot be served, the
 * request goes upstream as the incumbent — and if that were reported as nothing, both
 * arms would be the incumbent and EVERY candidate would look at parity. A false
 * equivalence is worse than a missing result, so an unservable arm is reported and the
 * backend drops the run rather than grading it.
 */
export interface AppliedArm {
  readonly variant: string;
  readonly applied: boolean;
}

export interface PreparedRequest {
  readonly body: string | undefined;
  readonly identity: ConfigIdentity | undefined;
  readonly deploymentId: string | undefined;
  readonly arm: AppliedArm | undefined;
}

/**
 * Prepare the body actually sent upstream. Every invalid or disabled state returns
 * the original bytes; observe-only is the default, not a policy convention.
 */
export async function prepareRequestBody(args: {
  provider: Provider;
  originalBody: string | undefined;
  runId: string;
  callSiteId: string | undefined;
  bypass: boolean;
  enforcementEnabled: boolean;
  policyRaw: string | undefined;
  experiment?: string | undefined;
  variant?: string | undefined;
  jobToken?: string | undefined;
  experimentPolicyRaw?: string | undefined;
}): Promise<PreparedRequest> {
  const originalIdentity = await configIdentity(args.provider, args.originalBody);
  const unchanged: PreparedRequest = {
    body: args.originalBody,
    identity: originalIdentity,
    deploymentId: undefined,
    arm: undefined,
  };
  if (args.bypass || !args.originalBody || !originalIdentity) return unchanged;

  // An arm is checked BEFORE a rollout and takes the request out of it. A rollout
  // patch stacked onto a measured arm would mean the arm we served is not the arm we
  // reported, which silently corrupts the comparison the experiment exists to make.
  const arm = matchingArm(args);
  if (arm) {
    return served(args, arm, originalIdentity, unchanged);
  }

  // A rollout rewrites traffic that never opted in per request, so it needs the call
  // site it was measured on. An arm does not: the caller addressed the arm itself.
  if (!args.callSiteId || !args.enforcementEnabled) return unchanged;
  const policy = parseDeploymentPolicy(args.policyRaw);
  if (
    !policy ||
    policy.provider !== args.provider ||
    policy.callSiteId !== args.callSiteId ||
    policy.sourceConfigId !== originalIdentity.configId ||
    !(await isInRollout(policy.id, args.runId, policy.rolloutPercent))
  ) {
    return unchanged;
  }
  const body = applyBoundedPatch(args.provider, args.originalBody, policy.patch);
  if (!body) return unchanged;
  const identity = await configIdentity(args.provider, body);
  if (!identity) return unchanged;
  return { body, identity, deploymentId: policy.id, arm: undefined };
}

/**
 * The arm this request asked to be in, if the policy names it.
 *
 * Deliberately NOT source-config matched, unlike a deployment policy. A rollout
 * rewrites traffic the host never opted into per request, so it must prove the config
 * is the one that was measured. An arm applies only because the caller stamped
 * `x-vmx-experiment` and `x-vmx-variant` itself, and an eval suite legitimately sends
 * configs that never appeared in production — requiring a source match would refuse
 * every one of them.
 */
function matchingArm(args: {
  provider: Provider;
  originalBody: string | undefined;
  callSiteId: string | undefined;
  experiment?: string | undefined;
  variant?: string | undefined;
  jobToken?: string | undefined;
  experimentPolicyRaw?: string | undefined;
}): ExperimentArm | undefined {
  if (!args.variant) return undefined;
  const policy = parseExperimentPolicy(args.experimentPolicyRaw);
  if (!policy || policy.provider !== args.provider) return undefined;
  if (policy.sourceModel !== undefined && readBodyModel(args.originalBody) !== policy.sourceModel) {
    return undefined;
  }

  if (policy.jobToken !== undefined) {
    // Addressed by URL, which is how the eval runner reaches us. The token carries the
    // scope, so no call-site header is required — an eval runs the customer's own code
    // untouched and will never set one.
    if (args.jobToken !== policy.jobToken) return undefined;
  } else {
    // Addressed by header, which is how a host runs its own in-app experiment.
    if (!args.experiment || policy.experimentId !== args.experiment) return undefined;
    if (policy.callSiteId !== args.callSiteId) return undefined;
  }
  return policy.arms.find((candidate) => candidate.variant === args.variant);
}

async function served(
  args: { provider: Provider; originalBody: string | undefined; enforcementEnabled: boolean },
  arm: ExperimentArm,
  originalIdentity: ConfigIdentity,
  unchanged: PreparedRequest,
): Promise<PreparedRequest> {
  const unserved: PreparedRequest = {
    ...unchanged,
    arm: { variant: arm.variant, applied: false },
  };
  // The env kill switch still stops a rewrite, but it reports the arm as unserved
  // rather than quietly turning a candidate into a second incumbent.
  if (!args.enforcementEnabled) return unserved;

  const applied: AppliedArm = { variant: arm.variant, applied: true };
  if (!hasLever(arm.patch)) {
    // The incumbent arm: the host's own body IS the configuration under test.
    return { ...unchanged, arm: applied };
  }
  const body = applyBoundedPatch(args.provider, args.originalBody ?? "", arm.patch);
  if (!body) return unserved;
  const identity = await configIdentity(args.provider, body);
  if (!identity) return unserved;
  return { body, identity, deploymentId: undefined, arm: applied };
}

/**
 * Parse an env-delivered experiment policy strictly; malformed control-plane state is
 * inert. Variants must be distinct — with a duplicate, which arm served a request is
 * unknowable, and an unknowable arm is a corrupted comparison rather than a near miss.
 */
export function parseExperimentPolicy(raw: string | undefined): ExperimentPolicy | undefined {
  const value = parseObject(raw);
  if (!value) return undefined;
  if (
    !hasOnlyKeys(value, [
      "experimentId",
      "jobToken",
      "provider",
      "callSiteId",
      "sourceModel",
      "arms",
    ])
  ) {
    return undefined;
  }
  const { experimentId, jobToken, provider, callSiteId, sourceModel, arms } = value;
  if (
    sourceModel !== undefined &&
    (typeof sourceModel !== "string" || sourceModel.trim() === "")
  ) {
    return undefined;
  }
  if (typeof experimentId !== "string" || experimentId.trim() === "") return undefined;
  if (jobToken !== undefined && (typeof jobToken !== "string" || jobToken.trim() === "")) {
    return undefined;
  }
  if (!isProvider(provider)) return undefined;
  if (typeof callSiteId !== "string" || callSiteId.trim() === "") return undefined;
  if (!Array.isArray(arms) || arms.length === 0) return undefined;

  const parsed: ExperimentArm[] = [];
  const seen = new Set<string>();
  for (const entry of arms) {
    if (!isObject(entry) || !hasOnlyKeys(entry, ["variant", "patch"])) return undefined;
    const { variant, patch } = entry;
    if (typeof variant !== "string" || variant.trim() === "") return undefined;
    if (seen.has(variant)) return undefined;
    if (!isObject(patch) || !hasOnlyKeys(patch, ["model", "reasoningEffort", "maxTokens"])) {
      return undefined;
    }
    if (!validArmPatch(patch)) return undefined;
    seen.add(variant);
    parsed.push({ variant, patch });
  }
  return {
    experimentId,
    provider,
    callSiteId,
    arms: parsed,
    ...(jobToken === undefined ? {} : { jobToken }),
    ...(sourceModel === undefined ? {} : { sourceModel }),
  };
}

type JsonObject = Record<string, unknown>;

/**
 * Hash the request-local configuration the gateway can prove from one request.
 *
 * Conversation messages are deliberately excluded from the system hash. This is a
 * raw system-content identity, not the learned template identity described by the
 * optimizer design; learning slots across requests belongs in a stateful layer.
 */
export async function configIdentity(
  provider: Provider,
  requestBody: string | undefined,
): Promise<ConfigIdentity | undefined> {
  const body = parseObject(requestBody);
  if (!body) return undefined;

  const system = withoutCacheFields(systemConfiguration(provider, body));
  const tools = withoutCacheFields(body["tools"] ?? body["functions"] ?? []);
  const params = parameterConfiguration(provider, body);
  const [systemHash, toolsHash, paramsHash] = await Promise.all([
    hashCanonical(system),
    hashCanonical(tools),
    hashCanonical(params),
  ]);
  const configId = await hashCanonical({ systemHash, toolsHash, paramsHash });
  return { systemHash, toolsHash, paramsHash, configId };
}

/** Apply only the three request-body levers authorized for the first gateway slice. */
export function applyBoundedPatch(
  provider: Provider,
  requestBody: string,
  patch: BoundedConfigPatch,
): string | undefined {
  const body = parseObject(requestBody);
  if (!body || !validPatch(patch)) return undefined;

  // Gemini selects its model in the URL, not the JSON body. Adding a dead body
  // field would stamp a model that was never served, so the body-only slice refuses.
  if (provider === "gemini" && patch.model !== undefined) return undefined;
  if (patch.model !== undefined) body["model"] = patch.model;
  if (
    provider === "openai" ||
    provider === "openrouter" ||
    provider === "deepseek"
  ) {
    applyOpenAiPatch(body, patch);
  } else if (provider === "anthropic") {
    applyAnthropicPatch(body, patch);
  } else {
    applyGeminiPatch(body, patch);
  }
  return JSON.stringify(body);
}

/** Stable run-level ramp assignment. Raising a ramp never removes an enrolled run. */
export async function isInRollout(
  deploymentId: string,
  runId: string,
  percent: RolloutPercent,
): Promise<boolean> {
  if (percent === 100) return true;
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(`${deploymentId}:${runId}`),
  );
  const bucket = new DataView(digest).getUint32(0) % 10_000;
  return bucket < percent * 100;
}

/** Parse an env-delivered policy strictly; malformed control-plane state is inert. */
export function parseDeploymentPolicy(raw: string | undefined): DeploymentPolicy | undefined {
  const value = parseObject(raw);
  if (!value) return undefined;
  if (!hasOnlyKeys(value, ["id", "provider", "callSiteId", "sourceConfigId", "rolloutPercent", "patch"])) {
    return undefined;
  }
  const { id, provider, callSiteId, sourceConfigId, rolloutPercent, patch } = value;
  if (typeof id !== "string" || id.trim() === "") return undefined;
  if (!isProvider(provider)) return undefined;
  if (typeof callSiteId !== "string" || callSiteId.trim() === "") return undefined;
  if (typeof sourceConfigId !== "string" || sourceConfigId === "") return undefined;
  if (!isRolloutPercent(rolloutPercent)) return undefined;
  if (!isObject(patch) || !hasOnlyKeys(patch, ["model", "reasoningEffort", "maxTokens"])) {
    return undefined;
  }
  if (!validPatch(patch)) return undefined;
  return { id, provider, callSiteId, sourceConfigId, rolloutPercent, patch };
}

/** The model named in a request body, if it names one (Gemini names it in the URL). */
function readBodyModel(requestBody: string | undefined): string | undefined {
  const body = parseObject(requestBody);
  const model = body?.["model"];
  return typeof model === "string" ? model : undefined;
}

function systemConfiguration(provider: Provider, body: JsonObject): unknown {
  if (provider === "anthropic") return body["system"] ?? null;
  if (provider === "gemini") {
    return body["systemInstruction"] ?? body["system_instruction"] ?? null;
  }
  const messages = body["messages"];
  if (!Array.isArray(messages)) return null;
  return messages.filter(
    (message): message is JsonObject =>
      isObject(message) && (message["role"] === "system" || message["role"] === "developer"),
  );
}

function parameterConfiguration(provider: Provider, body: JsonObject): JsonObject {
  if (provider === "anthropic") {
    return {
      provider,
      ...pick(body, ["model", "thinking", "output_config", "max_tokens"]),
      cache: cacheConfiguration(body),
    };
  }
  if (provider === "gemini") {
    return {
      provider,
      ...pick(body, ["model", "cachedContent", "cached_content"]),
      generationConfig: pickObject(body["generationConfig"] ?? body["generation_config"], [
        "thinkingConfig",
        "thinking_config",
        "maxOutputTokens",
        "max_output_tokens",
      ]),
      cache: cacheConfiguration(body),
    };
  }
  const openAiCompatible = {
    provider,
    ...pick(body, [
      "model",
      "reasoning_effort",
      "reasoning",
      "max_tokens",
      "max_completion_tokens",
      "prompt_cache_key",
      "service_tier",
    ]),
    cache: cacheConfiguration(body),
  };
  return provider === "deepseek"
    ? { ...openAiCompatible, ...pick(body, ["thinking"]) }
    : openAiCompatible;
}

const CACHE_FIELDS = new Set([
  "cache_control",
  "cacheControl",
  "cached_content",
  "cachedContent",
  "prompt_cache_key",
]);

function withoutCacheFields(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(withoutCacheFields);
  if (!isObject(value)) return value;
  const out: JsonObject = {};
  for (const [key, nested] of Object.entries(value)) {
    if (!CACHE_FIELDS.has(key)) out[key] = withoutCacheFields(nested);
  }
  return out;
}

/** Cache markers live inside provider-specific message/tool shapes; retain paths. */
function cacheConfiguration(value: unknown): readonly JsonObject[] {
  const found: JsonObject[] = [];
  collectCacheFields(value, "$", found);
  return found;
}

function collectCacheFields(value: unknown, path: string, found: JsonObject[]): void {
  if (Array.isArray(value)) {
    value.forEach((nested, index) => collectCacheFields(nested, `${path}/${index}`, found));
    return;
  }
  if (!isObject(value)) return;
  for (const key of Object.keys(value).sort()) {
    const nested = value[key];
    if (CACHE_FIELDS.has(key)) found.push({ path: `${path}/${key}`, value: nested });
    else collectCacheFields(nested, `${path}/${key}`, found);
  }
}

function applyOpenAiPatch(body: JsonObject, patch: BoundedConfigPatch): void {
  if (patch.reasoningEffort !== undefined) {
    const reasoning = body["reasoning"];
    if (isObject(reasoning)) reasoning["effort"] = patch.reasoningEffort;
    else body["reasoning_effort"] = patch.reasoningEffort;
  }
  if (patch.maxTokens !== undefined) {
    const key = Object.hasOwn(body, "max_completion_tokens")
      ? "max_completion_tokens"
      : "max_tokens";
    body[key] = patch.maxTokens;
  }
}

function applyAnthropicPatch(body: JsonObject, patch: BoundedConfigPatch): void {
  if (patch.reasoningEffort !== undefined) {
    const output = isObject(body["output_config"]) ? body["output_config"] : {};
    output["effort"] = patch.reasoningEffort;
    body["output_config"] = output;
  }
  if (patch.maxTokens !== undefined) body["max_tokens"] = patch.maxTokens;
}

function applyGeminiPatch(body: JsonObject, patch: BoundedConfigPatch): void {
  const generation = isObject(body["generationConfig"]) ? body["generationConfig"] : {};
  if (patch.reasoningEffort !== undefined) {
    const thinking = isObject(generation["thinkingConfig"])
      ? generation["thinkingConfig"]
      : {};
    thinking["thinkingLevel"] = patch.reasoningEffort;
    generation["thinkingConfig"] = thinking;
  }
  if (patch.maxTokens !== undefined) generation["maxOutputTokens"] = patch.maxTokens;
  if (Object.keys(generation).length > 0) body["generationConfig"] = generation;
}

/**
 * An arm's patch, which unlike a deployment patch MAY be empty: the incumbent arm
 * serves the host's own configuration, so "no lever" is the whole point of it.
 */
function validArmPatch(
  value: JsonObject | BoundedConfigPatch,
): value is BoundedConfigPatch {
  return hasLever(value) ? validPatch(value) : Object.keys(value).length === 0;
}

function hasLever(value: JsonObject | BoundedConfigPatch): boolean {
  return (
    value.model !== undefined ||
    value.reasoningEffort !== undefined ||
    value.maxTokens !== undefined
  );
}

function validPatch(value: JsonObject | BoundedConfigPatch): value is BoundedConfigPatch {
  const model = value.model;
  const reasoning = value.reasoningEffort;
  const maxTokens = value.maxTokens;
  if (model !== undefined && (typeof model !== "string" || model.trim() === "")) return false;
  if (
    reasoning !== undefined &&
    (typeof reasoning !== "string" || reasoning.trim() === "")
  ) return false;
  if (
    maxTokens !== undefined &&
    (typeof maxTokens !== "number" || !Number.isSafeInteger(maxTokens) || maxTokens <= 0)
  ) return false;
  return model !== undefined || reasoning !== undefined || maxTokens !== undefined;
}

function parseObject(raw: string | undefined): JsonObject | undefined {
  if (!raw) return undefined;
  try {
    const value: unknown = JSON.parse(raw);
    return isObject(value) ? value : undefined;
  } catch {
    return undefined;
  }
}

function isObject(value: unknown): value is JsonObject {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function pick(value: JsonObject, keys: readonly string[]): JsonObject {
  const out: JsonObject = {};
  for (const key of keys) {
    if (Object.hasOwn(value, key)) out[key] = value[key];
  }
  return out;
}

function pickObject(value: unknown, keys: readonly string[]): JsonObject {
  return isObject(value) ? pick(value, keys) : {};
}

function hasOnlyKeys(value: JsonObject, allowed: readonly string[]): boolean {
  const allowedSet = new Set(allowed);
  return Object.keys(value).every((key) => allowedSet.has(key));
}

function isProvider(value: unknown): value is Provider {
  return (
    value === "openai" ||
    value === "anthropic" ||
    value === "gemini" ||
    value === "openrouter" ||
    value === "deepseek"
  );
}

function isRolloutPercent(value: unknown): value is RolloutPercent {
  return value === 1 || value === 5 || value === 25 || value === 100;
}

async function hashCanonical(value: unknown): Promise<string> {
  const bytes = new TextEncoder().encode(canonicalJson(value));
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  const object = value as JsonObject;
  return `{${Object.keys(object)
    .sort()
    .map((key) => `${JSON.stringify(key)}:${canonicalJson(object[key])}`)
    .join(",")}}`;
}
