"""Campaign provenance capability over an injected append-once storage port."""

from collections.abc import Callable
from datetime import datetime

from valuemaxx.capabilities import CapabilitySpec, Mode, Surface, capability
from valuemaxx.core.acquisition import (
    AcquisitionRecord,
    RecordAcquisitionInput,
    RecordAcquisitionOutput,
)


def build_record_acquisition(
    *,
    write: Callable[[AcquisitionRecord], None],
    now: Callable[[], datetime],
) -> CapabilitySpec[RecordAcquisitionInput, RecordAcquisitionOutput]:
    """Bind immutable first receipt; API projection supplies authenticated tenant."""

    def handler(request: RecordAcquisitionInput) -> RecordAcquisitionOutput:
        write(
            AcquisitionRecord(
                tenant_id=request.tenant_id,
                source=request.source,
                campaign=request.campaign,
                received_at=now(),
            )
        )
        return RecordAcquisitionOutput(recorded=True)

    return capability(
        name="record_acquisition",
        input_model=RecordAcquisitionInput,
        output_model=RecordAcquisitionOutput,
        handler=handler,
        description=(
            "Record first campaign provenance for the authenticated tenant; "
            "not a verified company signup."
        ),
        surfaces=Surface.API | Surface.MCP | Surface.CLI,
        mode=Mode.REQUEST_RESPONSE,
    )
