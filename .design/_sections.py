INK, DIM, FAINT, PASS, RUST = "#16161a", "#55565c", "#83848a", "#1f7a52", "#b3502c"
BONE, LINE, DARK, DARKTXT, DARKDIM = "#faf8f3", "#e6e2d8", "#15161a", "#e9e6df", "#8f9299"
RULE = "rgba(22,22,26,0.16)"

def sections(frame: str = "") -> str:
    routes = [("In your own code",
               "One line where the thing actually happens — an order is fulfilled, a document clears review."),
              ("From an app you already use",
               "Connect it once and the event comes to us — a deal marked won, an invoice paid, a ticket resolved."),
              ("Days later, and still counted",
               "A deal that closes three weeks after the call still finds the spend that earned it, on your own id.")]
    route_html = "".join(
        f'<div class="route" style="animation-delay:{200+i*260}ms;padding-left:{0 if i==0 else 26}px;{"" if i==0 else "border-left:1px solid rgba(255,255,255,0.14);"}">'
        f'<span class="k" style="color:{DARKDIM};">{i+1:02d}</span>'
        f'<h4 class="fig" style="margin:8px 0 6px;font-size:21px;line-height:1.25;color:{DARKTXT};">{t}</h4>'
        f'<p style="font-size:14px;line-height:1.6;color:{DARKDIM};margin:0;">{d}</p></div>'
        for i, (t, d) in enumerate(routes))



    return f'''
    <section class="sec" style="border-top:1px solid {RULE};padding:64px 60px 70px;">
      <div style="display:grid;grid-template-columns:150px minmax(0,1fr);gap:44px;">
        <div class="k">The problem</div>
        <div>
          <h2 class="fig" style="margin:0;font-size:38px;line-height:1.12;max-width:24ch;">
            You know the bill. You do not know what it bought.</h2>

          <div class="probCaps">
            <div class="pcap" data-p="1">Last month your model calls came to
              <span class="m" style="font-size:19px;">$82,400</span>. On your bill that is one line.</div>
            <div class="pcap" data-p="2">It was
              <span class="m" style="font-size:19px;">2,412</span> separate calls, each one either
              worth making or not.</div>
            <div class="pcap" data-p="3">Some booked a meeting.
              <span style="color:{RUST};">Some produced nothing at all.</span></div>
            <div class="pcap" data-p="4">Nothing you have today tells you which was which &mdash;
              or that a cheaper model would have booked just as many.</div>
          </div>

          <div class="probGrid" id="prob" data-p="0"><i class="nil" style="transition-delay:154ms"></i><i class="earn" style="transition-delay:49ms"></i><i class="nil" style="transition-delay:548ms"></i><i class="nil" style="transition-delay:596ms"></i><i class="nil" style="transition-delay:519ms"></i><i class="nil" style="transition-delay:88ms"></i><i class="earn" style="transition-delay:71ms"></i><i class="nil" style="transition-delay:564ms"></i><i class="earn" style="transition-delay:579ms"></i><i class="nil" style="transition-delay:228ms"></i><i class="earn" style="transition-delay:596ms"></i><i class="earn" style="transition-delay:590ms"></i><i class="earn" style="transition-delay:50ms"></i><i class="earn" style="transition-delay:47ms"></i><i class="earn" style="transition-delay:136ms"></i><i class="nil" style="transition-delay:147ms"></i><i class="earn" style="transition-delay:584ms"></i><i class="nil" style="transition-delay:185ms"></i><i class="nil" style="transition-delay:584ms"></i><i class="earn" style="transition-delay:381ms"></i><i class="nil" style="transition-delay:64ms"></i><i class="earn" style="transition-delay:210ms"></i><i class="earn" style="transition-delay:544ms"></i><i class="earn" style="transition-delay:321ms"></i><i class="earn" style="transition-delay:464ms"></i><i class="nil" style="transition-delay:254ms"></i><i class="earn" style="transition-delay:249ms"></i><i class="nil" style="transition-delay:307ms"></i><i class="earn" style="transition-delay:351ms"></i><i class="earn" style="transition-delay:294ms"></i><i class="earn" style="transition-delay:74ms"></i><i class="nil" style="transition-delay:428ms"></i><i class="nil" style="transition-delay:350ms"></i><i class="nil" style="transition-delay:500ms"></i><i class="earn" style="transition-delay:79ms"></i><i class="earn" style="transition-delay:586ms"></i><i class="earn" style="transition-delay:321ms"></i><i class="nil" style="transition-delay:358ms"></i><i class="earn" style="transition-delay:593ms"></i><i class="earn" style="transition-delay:70ms"></i><i class="earn" style="transition-delay:276ms"></i><i class="earn" style="transition-delay:66ms"></i><i class="nil" style="transition-delay:317ms"></i><i class="earn" style="transition-delay:456ms"></i><i class="nil" style="transition-delay:395ms"></i><i class="earn" style="transition-delay:355ms"></i><i class="nil" style="transition-delay:472ms"></i><i class="nil" style="transition-delay:119ms"></i><i class="earn" style="transition-delay:223ms"></i><i class="earn" style="transition-delay:132ms"></i><i class="earn" style="transition-delay:407ms"></i><i class="earn" style="transition-delay:508ms"></i><i class="nil" style="transition-delay:459ms"></i><i class="earn" style="transition-delay:284ms"></i><i class="earn" style="transition-delay:440ms"></i><i class="earn" style="transition-delay:285ms"></i><i class="earn" style="transition-delay:367ms"></i><i class="earn" style="transition-delay:389ms"></i><i class="earn" style="transition-delay:154ms"></i><i class="nil" style="transition-delay:154ms"></i><i class="nil" style="transition-delay:238ms"></i><i class="nil" style="transition-delay:603ms"></i><i class="nil" style="transition-delay:288ms"></i><i class="nil" style="transition-delay:429ms"></i><i class="earn" style="transition-delay:579ms"></i><i class="nil" style="transition-delay:128ms"></i><i class="earn" style="transition-delay:527ms"></i><i class="earn" style="transition-delay:55ms"></i><i class="earn" style="transition-delay:572ms"></i><i class="earn" style="transition-delay:408ms"></i><i class="earn" style="transition-delay:493ms"></i><i class="earn" style="transition-delay:63ms"></i><i class="nil" style="transition-delay:213ms"></i><i class="earn" style="transition-delay:112ms"></i><i class="nil" style="transition-delay:53ms"></i><i class="nil" style="transition-delay:580ms"></i><i class="nil" style="transition-delay:103ms"></i><i class="earn" style="transition-delay:26ms"></i><i class="nil" style="transition-delay:212ms"></i><i class="earn" style="transition-delay:152ms"></i><i class="earn" style="transition-delay:355ms"></i><i class="earn" style="transition-delay:485ms"></i><i class="nil" style="transition-delay:499ms"></i><i class="earn" style="transition-delay:477ms"></i><i class="earn" style="transition-delay:319ms"></i><i class="nil" style="transition-delay:104ms"></i><i class="earn" style="transition-delay:271ms"></i><i class="earn" style="transition-delay:165ms"></i><i class="earn" style="transition-delay:210ms"></i><i class="earn" style="transition-delay:540ms"></i><i class="nil" style="transition-delay:556ms"></i><i class="earn" style="transition-delay:540ms"></i><i class="nil" style="transition-delay:93ms"></i><i class="earn" style="transition-delay:267ms"></i><i class="earn" style="transition-delay:171ms"></i><i class="nil" style="transition-delay:228ms"></i><i class="earn" style="transition-delay:514ms"></i><i class="nil" style="transition-delay:228ms"></i><i class="earn" style="transition-delay:199ms"></i><i class="earn" style="transition-delay:410ms"></i><i class="earn" style="transition-delay:232ms"></i><i class="nil" style="transition-delay:504ms"></i><i class="nil" style="transition-delay:29ms"></i><i class="earn" style="transition-delay:286ms"></i><i class="earn" style="transition-delay:198ms"></i><i class="earn" style="transition-delay:352ms"></i><i class="earn" style="transition-delay:357ms"></i><i class="earn" style="transition-delay:373ms"></i><i class="nil" style="transition-delay:104ms"></i><i class="nil" style="transition-delay:201ms"></i><i class="nil" style="transition-delay:494ms"></i><i class="earn" style="transition-delay:1ms"></i><i class="earn" style="transition-delay:352ms"></i><i class="earn" style="transition-delay:86ms"></i><i class="earn" style="transition-delay:122ms"></i><i class="earn" style="transition-delay:204ms"></i><i class="earn" style="transition-delay:182ms"></i><i class="earn" style="transition-delay:340ms"></i><i class="nil" style="transition-delay:405ms"></i><i class="earn" style="transition-delay:86ms"></i><i class="earn" style="transition-delay:174ms"></i><i class="earn" style="transition-delay:28ms"></i><i class="nil" style="transition-delay:476ms"></i><i class="earn" style="transition-delay:149ms"></i><i class="earn" style="transition-delay:610ms"></i><i class="earn" style="transition-delay:358ms"></i><i class="nil" style="transition-delay:561ms"></i><i class="nil" style="transition-delay:14ms"></i><i class="earn" style="transition-delay:105ms"></i><i class="earn" style="transition-delay:142ms"></i><i class="earn" style="transition-delay:199ms"></i><i class="earn" style="transition-delay:216ms"></i><i class="nil" style="transition-delay:217ms"></i><i class="nil" style="transition-delay:246ms"></i><i class="earn" style="transition-delay:333ms"></i><i class="nil" style="transition-delay:429ms"></i><i class="earn" style="transition-delay:62ms"></i><i class="earn" style="transition-delay:362ms"></i><i class="earn" style="transition-delay:597ms"></i><i class="earn" style="transition-delay:529ms"></i><i class="earn" style="transition-delay:513ms"></i><i class="nil" style="transition-delay:155ms"></i><i class="earn" style="transition-delay:19ms"></i><i class="earn" style="transition-delay:187ms"></i><i class="earn" style="transition-delay:153ms"></i><i class="nil" style="transition-delay:484ms"></i><i class="earn" style="transition-delay:123ms"></i><i class="earn" style="transition-delay:333ms"></i><i class="earn" style="transition-delay:543ms"></i><i class="earn" style="transition-delay:108ms"></i><i class="earn" style="transition-delay:58ms"></i><i class="nil" style="transition-delay:283ms"></i><i class="nil" style="transition-delay:100ms"></i><i class="earn" style="transition-delay:575ms"></i><i class="nil" style="transition-delay:64ms"></i><i class="earn" style="transition-delay:517ms"></i><i class="earn" style="transition-delay:204ms"></i><i class="earn" style="transition-delay:463ms"></i><i class="earn" style="transition-delay:489ms"></i><i class="earn" style="transition-delay:253ms"></i><i class="earn" style="transition-delay:265ms"></i><i class="earn" style="transition-delay:207ms"></i><i class="earn" style="transition-delay:140ms"></i><i class="earn" style="transition-delay:401ms"></i><i class="earn" style="transition-delay:74ms"></i><i class="earn" style="transition-delay:438ms"></i><i class="nil" style="transition-delay:310ms"></i><i class="earn" style="transition-delay:158ms"></i><i class="earn" style="transition-delay:374ms"></i><i class="nil" style="transition-delay:140ms"></i><i class="earn" style="transition-delay:224ms"></i><i class="earn" style="transition-delay:96ms"></i><i class="earn" style="transition-delay:498ms"></i><i class="nil" style="transition-delay:229ms"></i><i class="nil" style="transition-delay:441ms"></i><i class="earn" style="transition-delay:413ms"></i><i class="nil" style="transition-delay:200ms"></i><i class="nil" style="transition-delay:94ms"></i><i class="earn" style="transition-delay:19ms"></i><i class="nil" style="transition-delay:469ms"></i><i class="earn" style="transition-delay:18ms"></i><i class="earn" style="transition-delay:529ms"></i><i class="earn" style="transition-delay:524ms"></i><i class="earn" style="transition-delay:115ms"></i><i class="earn" style="transition-delay:234ms"></i><i class="earn" style="transition-delay:107ms"></i><i class="nil" style="transition-delay:278ms"></i><i class="nil" style="transition-delay:185ms"></i><i class="nil" style="transition-delay:132ms"></i><i class="earn" style="transition-delay:264ms"></i><i class="earn" style="transition-delay:549ms"></i><i class="earn" style="transition-delay:584ms"></i><i class="earn" style="transition-delay:334ms"></i><i class="nil" style="transition-delay:58ms"></i><i class="earn" style="transition-delay:187ms"></i><i class="earn" style="transition-delay:74ms"></i><i class="nil" style="transition-delay:17ms"></i><i class="earn" style="transition-delay:266ms"></i><i class="nil" style="transition-delay:227ms"></i><i class="nil" style="transition-delay:124ms"></i><i class="earn" style="transition-delay:347ms"></i><i class="earn" style="transition-delay:427ms"></i><i class="earn" style="transition-delay:274ms"></i><i class="earn" style="transition-delay:44ms"></i><i class="earn" style="transition-delay:244ms"></i><i class="earn" style="transition-delay:165ms"></i><i class="nil" style="transition-delay:185ms"></i><i class="nil" style="transition-delay:319ms"></i><i class="earn" style="transition-delay:543ms"></i><i class="earn" style="transition-delay:296ms"></i><i class="earn" style="transition-delay:182ms"></i><i class="nil" style="transition-delay:18ms"></i><i class="earn" style="transition-delay:37ms"></i><i class="nil" style="transition-delay:517ms"></i><i class="earn" style="transition-delay:194ms"></i><i class="earn" style="transition-delay:251ms"></i><i class="earn" style="transition-delay:108ms"></i><i class="earn" style="transition-delay:442ms"></i><i class="earn" style="transition-delay:559ms"></i><i class="earn" style="transition-delay:402ms"></i><i class="earn" style="transition-delay:315ms"></i><i class="earn" style="transition-delay:235ms"></i><i class="nil" style="transition-delay:143ms"></i><i class="earn" style="transition-delay:355ms"></i><i class="earn" style="transition-delay:132ms"></i><i class="nil" style="transition-delay:261ms"></i><i class="earn" style="transition-delay:56ms"></i><i class="nil" style="transition-delay:390ms"></i><i class="earn" style="transition-delay:288ms"></i><i class="earn" style="transition-delay:300ms"></i><i class="nil" style="transition-delay:189ms"></i><i class="nil" style="transition-delay:456ms"></i><i class="nil" style="transition-delay:372ms"></i><i class="earn" style="transition-delay:560ms"></i><i class="nil" style="transition-delay:35ms"></i><i class="earn" style="transition-delay:316ms"></i><i class="nil" style="transition-delay:187ms"></i><i class="nil" style="transition-delay:390ms"></i><i class="nil" style="transition-delay:285ms"></i><i class="earn" style="transition-delay:205ms"></i><i class="nil" style="transition-delay:5ms"></i><i class="nil" style="transition-delay:91ms"></i><i class="nil" style="transition-delay:600ms"></i><i class="nil" style="transition-delay:23ms"></i><i class="nil" style="transition-delay:238ms"></i><i class="nil" style="transition-delay:541ms"></i><i class="earn" style="transition-delay:158ms"></i><i class="earn" style="transition-delay:610ms"></i><i class="earn" style="transition-delay:333ms"></i><i class="earn" style="transition-delay:506ms"></i><i class="nil" style="transition-delay:148ms"></i><i class="nil" style="transition-delay:525ms"></i><i class="earn" style="transition-delay:517ms"></i><i class="nil" style="transition-delay:536ms"></i><i class="earn" style="transition-delay:582ms"></i><i class="earn" style="transition-delay:16ms"></i><i class="earn" style="transition-delay:598ms"></i><i class="earn" style="transition-delay:235ms"></i><i class="nil" style="transition-delay:42ms"></i><i class="nil" style="transition-delay:369ms"></i><i class="earn" style="transition-delay:385ms"></i><i class="earn" style="transition-delay:571ms"></i><i class="nil" style="transition-delay:19ms"></i><i class="earn" style="transition-delay:250ms"></i><i class="earn" style="transition-delay:3ms"></i><i class="earn" style="transition-delay:71ms"></i><i class="earn" style="transition-delay:515ms"></i><i class="earn" style="transition-delay:94ms"></i><i class="earn" style="transition-delay:67ms"></i><i class="earn" style="transition-delay:485ms"></i><i class="nil" style="transition-delay:76ms"></i><i class="earn" style="transition-delay:240ms"></i><i class="earn" style="transition-delay:210ms"></i><i class="nil" style="transition-delay:471ms"></i><i class="earn" style="transition-delay:391ms"></i><i class="nil" style="transition-delay:294ms"></i><i class="earn" style="transition-delay:203ms"></i><i class="nil" style="transition-delay:150ms"></i><i class="nil" style="transition-delay:311ms"></i><i class="earn" style="transition-delay:136ms"></i><i class="nil" style="transition-delay:62ms"></i><i class="earn" style="transition-delay:101ms"></i><i class="earn" style="transition-delay:501ms"></i><i class="nil" style="transition-delay:528ms"></i><i class="nil" style="transition-delay:477ms"></i><i class="earn" style="transition-delay:121ms"></i><i class="earn" style="transition-delay:562ms"></i><i class="nil" style="transition-delay:87ms"></i><i class="earn" style="transition-delay:17ms"></i><i class="nil" style="transition-delay:78ms"></i><i class="earn" style="transition-delay:460ms"></i><i class="earn" style="transition-delay:396ms"></i><i class="nil" style="transition-delay:215ms"></i><i class="nil" style="transition-delay:92ms"></i><i class="nil" style="transition-delay:536ms"></i><i class="nil" style="transition-delay:368ms"></i><i class="nil" style="transition-delay:520ms"></i><i class="nil" style="transition-delay:115ms"></i><i class="earn" style="transition-delay:236ms"></i><i class="earn" style="transition-delay:497ms"></i><i class="earn" style="transition-delay:162ms"></i><i class="nil" style="transition-delay:503ms"></i><i class="earn" style="transition-delay:415ms"></i><i class="nil" style="transition-delay:144ms"></i><i class="earn" style="transition-delay:385ms"></i><i class="nil" style="transition-delay:339ms"></i><i class="nil" style="transition-delay:346ms"></i><i class="earn" style="transition-delay:122ms"></i><i class="earn" style="transition-delay:200ms"></i><i class="earn" style="transition-delay:296ms"></i><i class="nil" style="transition-delay:66ms"></i><i class="earn" style="transition-delay:603ms"></i><i class="nil" style="transition-delay:438ms"></i><i class="earn" style="transition-delay:49ms"></i><i class="nil" style="transition-delay:52ms"></i><i class="earn" style="transition-delay:292ms"></i><i class="earn" style="transition-delay:152ms"></i><i class="nil" style="transition-delay:272ms"></i><i class="earn" style="transition-delay:323ms"></i><i class="nil" style="transition-delay:382ms"></i><i class="earn" style="transition-delay:438ms"></i><i class="earn" style="transition-delay:409ms"></i><i class="earn" style="transition-delay:567ms"></i><i class="earn" style="transition-delay:82ms"></i><i class="nil" style="transition-delay:420ms"></i><i class="earn" style="transition-delay:141ms"></i><i class="earn" style="transition-delay:293ms"></i><i class="earn" style="transition-delay:563ms"></i><i class="nil" style="transition-delay:483ms"></i><i class="earn" style="transition-delay:288ms"></i><i class="nil" style="transition-delay:266ms"></i><i class="earn" style="transition-delay:244ms"></i><i class="nil" style="transition-delay:570ms"></i><i class="earn" style="transition-delay:122ms"></i><i class="nil" style="transition-delay:165ms"></i><i class="nil" style="transition-delay:512ms"></i><i class="earn" style="transition-delay:509ms"></i><i class="earn" style="transition-delay:463ms"></i><i class="earn" style="transition-delay:460ms"></i><i class="earn" style="transition-delay:560ms"></i><i class="nil" style="transition-delay:92ms"></i><i class="nil" style="transition-delay:569ms"></i><i class="nil" style="transition-delay:244ms"></i><i class="nil" style="transition-delay:583ms"></i><i class="nil" style="transition-delay:20ms"></i><i class="earn" style="transition-delay:422ms"></i><i class="earn" style="transition-delay:536ms"></i><i class="nil" style="transition-delay:276ms"></i><i class="nil" style="transition-delay:63ms"></i><i class="earn" style="transition-delay:588ms"></i><i class="earn" style="transition-delay:128ms"></i><i class="earn" style="transition-delay:541ms"></i><i class="earn" style="transition-delay:221ms"></i><i class="nil" style="transition-delay:254ms"></i><i class="earn" style="transition-delay:456ms"></i><i class="earn" style="transition-delay:319ms"></i><i class="earn" style="transition-delay:22ms"></i><i class="nil" style="transition-delay:435ms"></i><i class="earn" style="transition-delay:484ms"></i><i class="earn" style="transition-delay:501ms"></i><i class="nil" style="transition-delay:400ms"></i><i class="earn" style="transition-delay:540ms"></i><i class="earn" style="transition-delay:459ms"></i><i class="nil" style="transition-delay:111ms"></i><i class="nil" style="transition-delay:155ms"></i><i class="earn" style="transition-delay:111ms"></i><i class="earn" style="transition-delay:468ms"></i><i class="nil" style="transition-delay:40ms"></i><i class="nil" style="transition-delay:128ms"></i><i class="nil" style="transition-delay:38ms"></i><i class="earn" style="transition-delay:311ms"></i><i class="earn" style="transition-delay:257ms"></i><i class="earn" style="transition-delay:447ms"></i><i class="earn" style="transition-delay:114ms"></i><i class="nil" style="transition-delay:307ms"></i><i class="earn" style="transition-delay:596ms"></i><i class="nil" style="transition-delay:267ms"></i><i class="nil" style="transition-delay:615ms"></i><i class="nil" style="transition-delay:550ms"></i><i class="nil" style="transition-delay:471ms"></i><i class="nil" style="transition-delay:323ms"></i><i class="earn" style="transition-delay:248ms"></i><i class="earn" style="transition-delay:240ms"></i><i class="earn" style="transition-delay:29ms"></i><i class="earn" style="transition-delay:314ms"></i><i class="nil" style="transition-delay:198ms"></i><i class="earn" style="transition-delay:430ms"></i><i class="nil" style="transition-delay:233ms"></i><i class="earn" style="transition-delay:379ms"></i><i class="nil" style="transition-delay:34ms"></i><i class="earn" style="transition-delay:430ms"></i><i class="nil" style="transition-delay:405ms"></i><i class="nil" style="transition-delay:299ms"></i><i class="earn" style="transition-delay:516ms"></i><i class="nil" style="transition-delay:507ms"></i><i class="earn" style="transition-delay:319ms"></i><i class="earn" style="transition-delay:198ms"></i><i class="nil" style="transition-delay:226ms"></i><i class="nil" style="transition-delay:302ms"></i><i class="nil" style="transition-delay:507ms"></i></div>

          <div style="display:flex;justify-content:space-between;margin-top:12px;">
            <span class="k">Each square is six calls</span>
            <span class="k probLeg">62% earned an outcome &middot; 38% bought nothing</span>
          </div>

          <div style="display:flex;gap:44px;margin-top:34px;flex-wrap:wrap;">
            <div><div class="k">Works with</div>
              <div class="m" style="font-size:13px;line-height:1.9;margin-top:6px;">
                openai &middot; anthropic &middot; gemini<br>deepseek &middot; openrouter</div></div>
            <div><div class="k">Sits under</div>
              <div class="m" style="font-size:13px;line-height:1.9;margin-top:6px;">
                vercel ai sdk &middot; langchain<br>opentelemetry &middot; raw http</div></div>
          </div>
        </div>
      </div>
    </section>


    <section class="sec" style="border-top:1px solid {RULE};padding:64px 60px;">
      <div style="display:grid;grid-template-columns:150px minmax(0,1fr);gap:44px;">
        <div class="k">How it works</div>
        <div>
          <h2 class="fig" style="margin:0;font-size:38px;line-height:1.12;max-width:26ch;">
            The same five steps, over and over, for as long as you leave it on.</h2>
          <p style="font-family:'Instrument Serif',Georgia,serif;font-size:19px;line-height:1.5;
            color:{DIM};margin:16px 0 0;max-width:60ch;">
            You do not drive any of it. This is the screen it all lands on.</p>
          <div class="phases"><div class="ph" style="animation-delay:160ms"><span class="k" style="color:{FAINT};">01</span><h4 class="fig" style="margin:7px 0 6px;font-size:21px;line-height:1.2;">Today</h4><p style="font-size:13.5px;line-height:1.6;color:{DIM};margin:0;">We price what you already run by the outcome it earned, not by tokens.</p></div><div class="ph" style="animation-delay:350ms"><span class="k" style="color:{FAINT};">02</span><h4 class="fig" style="margin:7px 0 6px;font-size:21px;line-height:1.2;">Search</h4><p style="font-size:13.5px;line-height:1.6;color:{DIM};margin:0;">Other setups are tried on your own traffic — model, prompt, parameters.</p></div><div class="ph" style="animation-delay:540ms"><span class="k" style="color:{FAINT};">03</span><h4 class="fig" style="margin:7px 0 6px;font-size:21px;line-height:1.2;">Your limits</h4><p style="font-size:13.5px;line-height:1.6;color:{DIM};margin:0;">Out goes anything that answers worse than your floor, or slower than your users will wait.</p></div><div class="ph" style="animation-delay:730ms"><span class="k" style="color:{FAINT};">04</span><h4 class="fig" style="margin:7px 0 6px;font-size:21px;line-height:1.2;">Winner</h4><p style="font-size:13.5px;line-height:1.6;color:{DIM};margin:0;">The cheapest one still standing takes over.</p></div><div class="ph" style="animation-delay:920ms"><span class="k" style="color:{FAINT};">05</span><h4 class="fig" style="margin:7px 0 6px;font-size:21px;line-height:1.2;">Rollout</h4><p style="font-size:13.5px;line-height:1.6;color:{DIM};margin:0;">Your traffic moves to it in stages, and the search starts again.</p></div></div>
          <div style="margin-top:40px;">{frame}</div>
          <div style="display:flex;align-items:baseline;gap:14px;margin-top:20px;flex-wrap:wrap;">
            <span class="k" style="white-space:nowrap;">If you want it to stop</span>
            <span style="font-size:15px;color:{DIM};">One click puts every call back on your
              baseline, within seconds &mdash; and it does that by itself the moment anything
              slips.</span>
          </div>
        </div>
      </div>
    </section>


    <section class="sec" style="background:{DARK};color:{DARKTXT};padding:64px 60px;">
      <div style="display:grid;grid-template-columns:150px minmax(0,1fr);gap:44px;">
        <div class="k" style="color:{PASS};">Turning it on</div>
        <div>
          <h2 class="fig" style="margin:0;font-size:38px;line-height:1.12;">Two calls. That is the whole integration.</h2>

          <div class="flow">
            <svg viewBox="0 0 900 236" style="width:100%;display:block;overflow:visible;">
              <defs>
                <path id="fwd" d="M 148 78 L 400 78"/>
                <path id="fwd2" d="M 500 78 L 752 78"/>
                <path id="ret" d="M 752 106 L 148 106"/>
                <path id="late" d="M 265 186 C 265 150 350 118 424 112"/>
                <path id="late2" d="M 635 186 C 635 150 550 118 476 112"/>
              </defs>

              <g class="node">
                <rect x="18" y="52" width="130" height="52" rx="9" fill="none"
                  stroke="rgba(255,255,255,0.30)"/>
                <text x="83" y="83" text-anchor="middle" class="nl">YOUR APP</text>
              </g>
              <g class="node vmx">
                <rect x="400" y="46" width="100" height="64" rx="9" fill="{PASS}"
                  fill-opacity="0.16" stroke="{PASS}"/>
                <text x="450" y="83" text-anchor="middle" class="nl"
                  fill="#7fe0b0">valuemaxx</text>
              </g>
              <g class="node">
                <rect x="752" y="52" width="130" height="52" rx="9" fill="none"
                  stroke="rgba(255,255,255,0.30)"/>
                <text x="817" y="83" text-anchor="middle" class="nl">YOUR PROVIDER</text>
              </g>

              <line x1="148" y1="78" x2="400" y2="78" stroke="rgba(255,255,255,0.16)"/>
              <line x1="500" y1="78" x2="752" y2="78" stroke="rgba(255,255,255,0.16)"/>
              <line x1="148" y1="106" x2="752" y2="106" stroke="rgba(255,255,255,0.10)"
                stroke-dasharray="3 4"/>
              <path d="M 265 186 C 265 150 350 118 424 112" fill="none"
                stroke="rgba(255,255,255,0.14)" stroke-dasharray="4 5"/>
              <path d="M 635 186 C 635 150 550 118 476 112" fill="none"
                stroke="rgba(255,255,255,0.14)" stroke-dasharray="4 5"/>

              <g class="node">
                <rect x="150" y="188" width="230" height="42" rx="9" fill="none"
                  stroke="rgba(255,255,255,0.24)" stroke-dasharray="4 4"/>
                <text x="265" y="207" text-anchor="middle" class="fl"
                  fill="rgba(233,230,223,0.78)">FROM YOUR OWN CODE</text>
                <text x="265" y="221" text-anchor="middle" class="fl">one line where it happens</text>
              </g>
              <g class="node">
                <rect x="520" y="188" width="230" height="42" rx="9" fill="none"
                  stroke="rgba(255,255,255,0.24)" stroke-dasharray="4 4"/>
                <text x="635" y="207" text-anchor="middle" class="fl"
                  fill="rgba(233,230,223,0.78)">FROM AN APP YOU ALREADY USE</text>
                <text x="635" y="221" text-anchor="middle" class="fl">connect it once, we listen</text>
              </g>

              <circle class="pk a" r="4.5" fill="#7fe0b0"/>
              <circle class="pk b" r="4.5" fill="#7fe0b0"/>
              <circle class="pk c" r="4.5" fill="{DARKTXT}"/>
              <circle class="pk d" r="5" fill="#7fe0b0"/>
              <circle class="pk e" r="5" fill="#7fe0b0"/>

              <text x="274" y="42" text-anchor="middle" class="fl">the call, one line changed</text>
              <text x="817" y="130" text-anchor="middle" class="fl">on your own key, untouched</text>
              <text x="450" y="160" text-anchor="middle" class="fl fl-late">either one &mdash; minutes, or days, later</text>
            </svg>
          </div>

          <div style="display:grid;grid-template-columns:1fr 1fr;gap:24px;margin-top:34px;">
            <div>
              <div class="k" style="color:{DARKDIM};margin-bottom:9px;">01 &middot; point your calls at us</div>
              <pre class="m code" style="margin:0;padding:16px 18px;background:rgba(255,255,255,0.05);
                border:1px solid rgba(255,255,255,0.10);border-radius:10px;font-size:11.5px;
                line-height:1.75;overflow:auto;color:{DARKTXT};">client = OpenAI(
  base_url=<span class="swap">"https://valuemaxx-gw.fly.dev/openai/v1"</span>,
  default_headers={{"x-vmx-run-id": order_id}},
)</pre></div>
            <div>
              <div class="k" style="color:{DARKDIM};margin-bottom:9px;">02 &middot; tell us when it worked</div>
              <pre class="m code" style="margin:0;padding:16px 18px;background:rgba(255,255,255,0.05);
                border:1px solid rgba(255,255,255,0.10);border-radius:10px;font-size:11.5px;
                line-height:1.75;overflow:auto;color:{DARKTXT};">POST /v1/outcome
{{ "name": "order_fulfilled",
  "run_id": order_id, "value": 129.00 }}</pre></div>
          </div>

          <div style="margin-top:34px;padding-top:24px;border-top:1px solid rgba(255,255,255,0.14);">
            <div style="margin-bottom:20px;">
              <span class="k" style="color:{PASS};">Connected in one click</span>
              <p style="font-family:'Instrument Serif',Georgia,serif;font-size:21px;line-height:1.4;
                color:{DARKTXT};margin:9px 0 0;max-width:60ch;">
                Pick the event that means it worked. Or point any webhook you already send
                at us.</p>
            </div>
            <div class="conns"><div class="conn"><svg viewBox="0 0 24 24" width="21" height="21" fill="#635BFF" aria-hidden="true"><path d="M13.976 9.15c-2.172-.806-3.356-1.426-3.356-2.409 0-.831.683-1.305 1.901-1.305 2.227 0 4.515.858 6.09 1.631l.89-5.494C18.252.975 15.697 0 12.165 0 9.667 0 7.589.654 6.104 1.872 4.56 3.147 3.757 4.992 3.757 7.218c0 4.039 2.467 5.76 6.476 7.219 2.585.92 3.445 1.574 3.445 2.583 0 .98-.84 1.545-2.354 1.545-1.875 0-4.965-.921-6.99-2.109l-.9 5.555C5.175 22.99 8.385 24 11.714 24c2.641 0 4.843-.624 6.328-1.813 1.664-1.305 2.525-3.236 2.525-5.732 0-4.128-2.524-5.851-6.594-7.305h.003z"/></svg><span class="conn-name">stripe</span></div><div class="conn"><svg viewBox="0 0 24 24" width="21" height="21" fill="#FF7A59" aria-hidden="true"><path d="M18.164 7.93V5.084a2.198 2.198 0 001.267-1.978v-.067A2.2 2.2 0 0017.238.845h-.067a2.2 2.2 0 00-2.193 2.193v.067a2.196 2.196 0 001.252 1.973l.013.006v2.852a6.22 6.22 0 00-2.969 1.31l.012-.01-7.828-6.095A2.497 2.497 0 104.3 4.656l-.012.006 7.697 5.991a6.176 6.176 0 00-1.038 3.446c0 1.343.425 2.588 1.147 3.607l-.013-.02-2.342 2.343a1.968 1.968 0 00-.58-.095h-.002a2.033 2.033 0 102.033 2.033 1.978 1.978 0 00-.1-.595l.005.014 2.317-2.317a6.247 6.247 0 104.782-11.134l-.036-.005zm-.964 9.378a3.206 3.206 0 113.215-3.207v.002a3.206 3.206 0 01-3.207 3.207z"/></svg><span class="conn-name">hubspot</span></div><div class="conn"><svg viewBox="0 0 24 24" width="21" height="21" fill="#78A300" aria-hidden="true"><path d="M12.914 2.904V16.29L24 2.905H12.914zM0 2.906C0 5.966 2.483 8.45 5.543 8.45s5.542-2.484 5.543-5.544H0zm11.086 4.807L0 21.096h11.086V7.713zm7.37 7.84c-3.063 0-5.542 2.48-5.542 5.543H24c0-3.06-2.48-5.543-5.543-5.543z"/></svg><span class="conn-name">zendesk</span></div><div class="conn"><svg viewBox="0 0 24 24" width="21" height="21" fill="#00A1E0" aria-hidden="true"><path d="M10.006 5.415a4.195 4.195 0 013.045-1.306c1.56 0 2.954.9 3.69 2.205.63-.3 1.35-.45 2.1-.45 2.85 0 5.159 2.34 5.159 5.22s-2.31 5.22-5.176 5.22c-.345 0-.69-.044-1.02-.104a3.75 3.75 0 01-3.3 1.95c-.6 0-1.155-.15-1.65-.375A4.314 4.314 0 018.88 20.4a4.302 4.302 0 01-4.05-2.82c-.27.062-.54.076-.825.076-2.204 0-4.005-1.8-4.005-4.05 0-1.5.811-2.805 2.01-3.51-.255-.57-.39-1.2-.39-1.846 0-2.58 2.1-4.65 4.65-4.65 1.53 0 2.85.705 3.72 1.8"/></svg><span class="conn-name">salesforce</span></div><div class="conn"><svg viewBox="0 0 24 24" width="21" height="21" fill="#5E6AD2" aria-hidden="true"><path d="M2.886 4.18A11.982 11.982 0 0 1 11.99 0C18.624 0 24 5.376 24 12.009c0 3.64-1.62 6.903-4.18 9.105L2.887 4.18ZM1.817 5.626l16.556 16.556c-.524.33-1.075.62-1.65.866L.951 7.277c.247-.575.537-1.126.866-1.65ZM.322 9.163l14.515 14.515c-.71.172-1.443.282-2.195.322L0 11.358a12 12 0 0 1 .322-2.195Zm-.17 4.862 9.823 9.824a12.02 12.02 0 0 1-9.824-9.824Z"/></svg><span class="conn-name">linear</span></div><div class="conn"><svg viewBox="0 0 24 24" width="21" height="21" fill="#7AB55C" aria-hidden="true"><path d="M15.337 23.979l7.216-1.561s-2.604-17.613-2.625-17.73c-.018-.116-.114-.192-.211-.192s-1.929-.136-1.929-.136-1.275-1.274-1.439-1.411c-.045-.037-.075-.057-.121-.074l-.914 21.104h.023zM11.71 11.305s-.81-.424-1.774-.424c-1.447 0-1.504.906-1.504 1.141 0 1.232 3.24 1.715 3.24 4.629 0 2.295-1.44 3.76-3.406 3.76-2.354 0-3.54-1.465-3.54-1.465l.646-2.086s1.245 1.066 2.28 1.066c.675 0 .975-.545.975-.932 0-1.619-2.654-1.694-2.654-4.359-.034-2.237 1.571-4.416 4.827-4.416 1.257 0 1.875.361 1.875.361l-.945 2.715-.02.01zM11.17.83c.136 0 .271.038.405.135-.984.465-2.064 1.639-2.508 3.992-.656.213-1.293.405-1.889.578C7.697 3.75 8.951.84 11.17.84V.83zm1.235 2.949v.135c-.754.232-1.583.484-2.394.736.466-1.777 1.333-2.645 2.085-2.971.193.501.309 1.176.309 2.1zm.539-2.234c.694.074 1.141.867 1.429 1.755-.349.114-.735.231-1.158.366v-.252c0-.752-.096-1.371-.271-1.871v.002zm2.992 1.289c-.02 0-.06.021-.078.021s-.289.075-.714.21c-.423-1.233-1.176-2.37-2.508-2.37h-.115C12.135.209 11.669 0 11.265 0 8.159 0 6.675 3.877 6.21 5.846c-1.194.365-2.063.636-2.16.674-.675.213-.694.232-.772.87-.075.462-1.83 14.063-1.83 14.063L15.009 24l.927-21.166z"/></svg><span class="conn-name">shopify</span></div><div class="conn"><svg viewBox="0 0 24 24" width="21" height="21" fill="#1F8DED" aria-hidden="true"><path d="M21 0H3C1.343 0 0 1.343 0 3v18c0 1.658 1.343 3 3 3h18c1.658 0 3-1.342 3-3V3c0-1.657-1.342-3-3-3zm-5.801 4.399c0-.44.36-.8.802-.8.44 0 .8.36.8.8v10.688c0 .442-.36.801-.8.801-.443 0-.802-.359-.802-.801V4.399zM11.2 3.994c0-.44.357-.799.8-.799s.8.359.8.799v11.602c0 .44-.357.8-.8.8s-.8-.36-.8-.8V3.994zm-4 .405c0-.44.359-.8.799-.8.443 0 .802.36.802.8v10.688c0 .442-.36.801-.802.801-.44 0-.799-.359-.799-.801V4.399zM3.199 6c0-.442.36-.8.802-.8.44 0 .799.358.799.8v7.195c0 .441-.359.8-.799.8-.443 0-.802-.36-.802-.8V6zM20.52 18.202c-.123.105-3.086 2.593-8.52 2.593-5.433 0-8.397-2.486-8.521-2.593-.335-.288-.375-.792-.086-1.128.285-.334.79-.375 1.125-.09.047.041 2.693 2.211 7.481 2.211 4.848 0 7.456-2.186 7.479-2.207.334-.289.839-.25 1.128.086.289.336.25.84-.086 1.128zm.281-5.007c0 .441-.36.8-.801.8-.441 0-.801-.36-.801-.8V6c0-.442.361-.8.801-.8.441 0 .801.357.801.8v7.195z"/></svg><span class="conn-name">intercom</span></div></div>
          </div>
        </div>
      </div>
    </section>



    <section class="sec" style="border-top:1px solid {RULE};padding:78px 60px 64px;">
      <div style="display:flex;align-items:flex-end;justify-content:space-between;gap:50px;flex-wrap:wrap;">
        <div>
          <h2 class="fig" style="margin:0;font-size:54px;line-height:1.04;max-width:15ch;">
            Find out what one outcome costs you.</h2>
          <p style="font-size:16px;color:{DIM};margin:16px 0 0;max-width:46ch;">
            One changed base URL. Your first cost-per-outcome figure, with its confidence,
            in about five minutes.</p>
          <div style="display:flex;gap:10px;margin-top:26px;">
            <button class="pill pill-solid">Start free</button>
            <button class="pill pill-ghost">Talk to us</button>
          </div>
        </div>
        <div class="m" style="font-size:12.5px;line-height:2;color:{FAINT};">
          1 &middot; sign in<br>2 &middot; copy your vmx_ key<br>3 &middot; point base_url at us<br>4 &middot; watch the first call land</div>
      </div>
      <div style="display:flex;gap:52px;margin-top:44px;padding-top:22px;
        border-top:1px solid {RULE};flex-wrap:wrap;">
        <div style="max-width:34ch;">
          <div class="k" style="margin-bottom:5px;">If we go down</div>
          <span style="font-size:14.5px;color:{DIM};">Your app keeps working. Calls fall
            straight through to your provider on your own key.</span></div>
        <div style="max-width:34ch;">
          <div class="k" style="margin-bottom:5px;">What we can see</div>
          <span style="font-size:14.5px;color:{DIM};">What each call cost and whether it
            worked. Not what it said.</span></div>
      </div>
    </section>

    <footer style="border-top:1px solid {RULE};padding:26px 60px 34px;display:flex;
      justify-content:space-between;align-items:center;flex-wrap:wrap;gap:16px;">
      <span class="m" style="font-size:12px;color:{FAINT};">© 2026 valuemaxx</span>
      <span class="m" style="font-size:12px;color:{FAINT};">Security · Privacy · Terms · Sign in</span>
    </footer>
'''
