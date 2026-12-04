#!/usr/bin/env python3
"""
Solar Petrol v6.0 Executive Resume Compiler (HTML -> Headless Chrome Vector PDF).
Builds an exact 2-page Letter PDF matching NeverRender Labs' Solar Petrol aesthetic
for Matthew Cole Wyatt (TERMINAL v6.0 // Dec 2026).
"""
import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile


RESUME_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Matthew Cole Wyatt - NeverRender Labs Solar Petrol Resume v6.0 (Dec 2026)</title>
<style>
  @page {
    size: letter portrait;
    margin: 0;
  }
  * {
    box-sizing: border-box;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }
  html, body {
    margin: 0;
    padding: 0;
    background: #FFFFFF;
    color: #102530;
    font-family: "Segoe UI", "Inter", system-ui, -apple-system, sans-serif;
    font-size: 9.2pt;
    line-height: 1.38;
  }
  .page {
    width: 8.5in;
    height: 11in;
    padding: 0.42in 0.48in 0.36in 0.48in;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    page-break-after: always;
    overflow: hidden;
  }
  .page:last-child {
    page-break-after: auto;
  }
  .top-rule {
    display: flex;
    height: 4px;
    margin-bottom: 10px;
  }
  .top-rule .r-petrol { flex: 1; background: #0B2D3D; }
  .top-rule .r-orange { width: 2.3in; background: #FF6B2B; }
  .header {
    text-align: center;
    margin-bottom: 10px;
  }
  .name {
    margin: 0;
    font-size: 21pt;
    font-weight: 900;
    letter-spacing: 0.04em;
    color: #0B222D;
    line-height: 1.08;
  }
  .subtitle {
    margin: 4px 0 4px;
    font-size: 8.6pt;
    font-weight: 800;
    letter-spacing: 0.05em;
    color: #163D4F;
    text-transform: uppercase;
  }
  .badges {
    font-family: "Consolas", "Cascadia Mono", ui-monospace, monospace;
    font-size: 7.4pt;
    font-weight: 700;
    color: #D94E14;
    letter-spacing: 0.03em;
    margin-bottom: 6px;
  }
  .contact-bar {
    font-size: 8.5pt;
    color: #1B3B4B;
    border-top: 1px solid #C9D8E0;
    padding-top: 5px;
    display: flex;
    justify-content: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .contact-bar .sep { color: #FF6B2B; font-weight: 700; }
  .section-bar {
    display: flex;
    align-items: center;
    background: #0B2938;
    color: #FFFFFF;
    font-size: 8.2pt;
    font-weight: 800;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    padding: 5px 10px;
    border-left: 4px solid #FF6B2B;
    border-right: 4px solid #FF6B2B;
    margin: 10px 0 8px;
  }
  .profile-text {
    margin: 0 0 8px;
    font-size: 8.9pt;
    line-height: 1.42;
    color: #1B3340;
  }
  .profile-text strong { color: #0B222D; }
  .profile-text .hl { color: #D94E14; font-weight: 700; }
  .stack-strip {
    background: #F1F6F9;
    border-left: 3.5px solid #0090B8;
    border-top: 1px solid #D4E3EB;
    border-right: 1px solid #D4E3EB;
    border-bottom: 1px solid #D4E3EB;
    padding: 6px 9px;
    font-family: "Consolas", "Cascadia Mono", ui-monospace, monospace;
    font-size: 7.0pt;
    line-height: 1.48;
    color: #0B2938;
    margin-bottom: 4px;
  }
  .stack-strip .stk-lbl {
    color: #D94E14;
    font-weight: 700;
  }
  .pillars-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }
  .pillar-box {
    background: #F6FAFC;
    border: 1px solid #D3E1E8;
    border-top: 2.5px solid #0090B8;
    border-bottom: 2px solid #FF6B2B;
    padding: 8px 10px;
  }
  .pillar-box.is-right {
    border-top-color: #FF6B2B;
    border-bottom-color: #0090B8;
  }
  .pillar-head {
    font-family: "Consolas", "Cascadia Mono", ui-monospace, monospace;
    font-size: 7.7pt;
    font-weight: 700;
    color: #0B2938;
    margin-bottom: 5px;
  }
  .pillar-head .num { color: #D94E14; }
  .pillar-box ul {
    margin: 0;
    padding-left: 14px;
    font-size: 8.2pt;
    line-height: 1.38;
    color: #1F3947;
  }
  .pillar-box li { margin-bottom: 3.5px; }
  .pillar-box li:last-child { margin-bottom: 0; }
  .pillar-box li strong { color: #0B222D; }
  .project-item {
    border-left: 3px solid #FF6B2B;
    padding-left: 9px;
    margin-bottom: 8px;
  }
  .project-item.is-cyan { border-left-color: #0090B8; }
  .project-item:last-child { margin-bottom: 0; }
  .project-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 8px;
    margin-bottom: 2px;
  }
  .project-title {
    font-size: 8.7pt;
    font-weight: 800;
    color: #0B222D;
  }
  .project-tag {
    font-family: "Consolas", "Cascadia Mono", ui-monospace, monospace;
    font-size: 7.1pt;
    font-weight: 700;
    color: #D94E14;
    white-space: nowrap;
  }
  .project-desc {
    margin: 0;
    font-size: 8.3pt;
    line-height: 1.38;
    color: #1F3947;
  }
  .project-desc strong { color: #0B222D; }
  .project-desc .hl { color: #D94E14; font-weight: 700; }
  .role-item {
    border-left: 3px solid #0B2938;
    padding-left: 10px;
    margin-bottom: 10px;
  }
  .role-item.is-lead { border-left-color: #FF6B2B; }
  .role-item.is-eval { border-left-color: #0090B8; }
  .role-title {
    font-size: 8.8pt;
    font-weight: 800;
    color: #0B222D;
    text-transform: uppercase;
  }
  .role-title .org { color: #D94E14; }
  .role-meta {
    font-size: 8.0pt;
    font-weight: 600;
    color: #466270;
    margin: 1px 0 4px;
  }
  .role-item ul {
    margin: 0;
    padding-left: 15px;
    font-size: 8.35pt;
    line-height: 1.40;
    color: #1B3340;
  }
  .role-item li { margin-bottom: 3.5px; }
  .role-item li:last-child { margin-bottom: 0; }
  .role-item li strong { color: #0B222D; }
  .verify-box {
    background: #F1F6F9;
    border: 1px solid #C8DAE4;
    border-top: 2.5px solid #0B2938;
    border-bottom: 2.5px solid #FF6B2B;
    padding: 9px 12px;
    margin-top: 8px;
  }
  .verify-title {
    font-family: "Consolas", "Cascadia Mono", ui-monospace, monospace;
    font-size: 7.8pt;
    font-weight: 700;
    color: #0B2938;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin-bottom: 5px;
  }
  .verify-box ul {
    margin: 0;
    padding-left: 15px;
    font-size: 8.1pt;
    line-height: 1.45;
    color: #1B3340;
  }
  .verify-box .link { color: #D94E14; font-weight: 700; }
  .footer-wrap {
    margin-top: auto;
  }
  .footer-rule {
    display: flex;
    height: 3px;
    margin-bottom: 5px;
  }
  .footer-rule .f-petrol { flex: 1; background: #0B2D3D; }
  .footer-rule .f-orange { width: 2.2in; background: #FF6B2B; }
  .footer-meta {
    display: flex;
    justify-content: space-between;
    font-family: "Consolas", "Cascadia Mono", ui-monospace, monospace;
    font-size: 7.4pt;
    color: #546E7A;
  }
  .footer-meta .right {
    color: #D94E14;
    font-weight: 700;
  }
</style>
</head>
<body>

  <!-- PAGE 1 -->
  <div class="page">
    <div>
      <div class="top-rule"><div class="r-petrol"></div><div class="r-orange"></div></div>

      <header class="header">
        <h1 class="name">MATTHEW COLE WYATT</h1>
        <div class="subtitle">LEAD AI ANIMATION EDITOR, MOTION &amp; VISUAL SYNTHESIS DIRECTOR, AND AGENTIC SYSTEMS ARCHITECT</div>
        <div class="badges">[ TERMINAL v6.0: PERIODIC SWITCHBOARD ] * [ GOOGLE LABS FEATURED ] * [ C2PA + 100% DATA SOVEREIGNTY ]</div>
        <div class="contact-bar">
          <span>Oceanside &amp; San Diego, CA (Remote)</span>
          <span class="sep">|</span>
          <span>760.310.0706</span>
          <span class="sep">|</span>
          <span>creator@renderwithoutcode.com</span>
          <span class="sep">|</span>
          <span>renderwithoutcode.com</span>
        </div>
      </header>

      <div class="section-bar">PROFESSIONAL PROFILE &amp; CORE ETHOS</div>
      <p class="profile-text">
        Over 15 years of mission-critical technical operations, secure logistics, and hardware diagnostics paired with
        <strong>motion design, code-driven motion pipelines, narrative AI animation editing, optical continuity engineering, and multi-agent orchestration</strong>.
        A <span class="hl">Google Labs Featured</span> director and creative technologist who resolves off-model drift, garbled AI audio, and workflow bottlenecks via Adobe After Effects, HTML5 Canvas, SVG, FFmpeg, Python STFT DSP, deterministic keyframes, C2PA provenance, and <strong>100% client data sovereignty</strong>.
      </p>
      <div class="stack-strip">
        <span class="stk-lbl">MOTION &amp; CODE //</span> After Effects // Kinetic Typography // 2.5D Parallax // Tracked Composites // HTML5 Canvas // SVG // FFmpeg<br>
        <span class="stk-lbl">AI &amp; SYSTEMS &nbsp;//</span> Antigravity IDE // Gemini 4 Carbon &amp; Neon // Flow (Veo/Omni) // Premiere Pro // Lightroom C2PA // Python STFT &amp; CV
      </div>

      <div class="section-bar">CORE ARCHITECTURAL PILLARS (MOTION, MEDIA &amp; SOVEREIGN AI)</div>
      <div class="pillars-grid">
        <div class="pillar-box">
          <div class="pillar-head"><span class="num">[01]</span> MOTION DESIGN &amp; GENERATIVE CINEMA</div>
          <ul>
            <li><strong>Motion &amp; Compositing:</strong> Adobe After Effects, kinetic typography, 2.5D parallax rigs, tracked composites, and deterministic bookend locking (Veo / Flow / Omni).</li>
            <li><strong>Code-Driven Motion:</strong> Programmatic HTML5 Canvas visuals, vector SVG motion, FFmpeg batch rendering, and 2048x2048 3-angle character turnaround rigs.</li>
            <li><strong>Optical Grading &amp; C2PA:</strong> Custom Lightroom halation LUTs, Python planar homography CV, physical lens optics, and C2PA provenance signing.</li>
            <li><strong>Forensic Multi-Stem Audio:</strong> Zero-phase Python STFT stem separation and vocal-pocket mastering (48 kHz, -14.0 LUFS) finished in Premiere Pro.</li>
          </ul>
        </div>
        <div class="pillar-box is-right">
          <div class="pillar-head"><span class="num">[02]</span> AGENTIC SYSTEMS &amp; INFRASTRUCTURE</div>
          <ul>
            <li><strong>Multi-Agent Fleet:</strong> D-Suite and Antigravity IDE orchestration (Gemini 4 Carbon &amp; Neon), custom skills, living voice-corpus guardrails, and lean context architecture.</li>
            <li><strong>Frontier Stress-Testing (Si-14):</strong> Multi-trap optoelectronic, oblique-frustum, color-science, and bus-ceiling benchmarks audited with closed-form Python solvers.</li>
            <li><strong>Dual-Layer Concierge (DEE):</strong> Air-gapped public Gemini Notebook front desks paired with private operational intelligence vaults and strict zero-PII isolation.</li>
            <li><strong>Sovereign Compute &amp; Open Code:</strong> Bare-metal AMD Ryzen 7 6800U pipelines, WireGuard VPN isolation, zero-lag static web chassis, and open-source TF-14 utilities.</li>
          </ul>
        </div>
      </div>

      <div class="section-bar">FEATURED PROJECTS &amp; LIVE PRODUCTION DEPLOYMENTS</div>

      <div class="project-item">
        <div class="project-head">
          <span class="project-title">WAWYS Anthology, Area 33 &amp; Keystone Labs (K-19) // AI Cinema &amp; STFT DSP</span>
          <span class="project-tag">[SHIPPED AI CINEMA // NOV - DEC 2026]</span>
        </div>
        <p class="project-desc">
          Directed, animated, composited, and mastered original narrative AI releases (<span class="hl">We Are What You See</span>, <span class="hl">To Jax, With Servitude</span>, and <span class="hl">From NeverRender: With Sludge, Jackson</span>) using <strong>2048x2048 3-angle turnarounds</strong>, Adobe After Effects kinetic typography and tracked composites, C2PA-signed Lightroom plates, and custom Python zero-phase STFT audio repair (<strong>stft_forensic_stem_repair.py v4.1</strong>, <strong>master_4stem_vocal_pocket.py v3.2</strong>) at 48 kHz / -14.4 LUFS, driving <span class="hl">46.9% organic YouTube Search discovery</span> across the <strong>TERMINAL v6.0</strong> web architecture.
        </p>
      </div>

      <div class="project-item is-cyan">
        <div class="project-head">
          <span class="project-title">Si-14 Neon Stress-Test Lab &amp; The Fold (TF-14) // Frontier Benchmarks &amp; Open-Source Code</span>
          <span class="project-tag">[PYTHON VERIFIED // DEC 2026]</span>
        </div>
        <p class="project-desc">
          Engineered unedited frontier model torture-test runs (<strong>Gemini 4 Neon Extra Part 2: 5m 54s</strong> and <strong>Part 1: 2m 47s</strong> compute walls) spanning semi-polar InGaN/AlInGaP optoelectronics, 1052N oblique anamorphic frustum stretch (<strong>7.46x</strong>), ACES 1.3 RGC color math, and Ryzen 7 6800U VCN 3.0 bus ceilings (<strong>27.96 GB/s vs. 58.56 GB/s</strong>), backed by closed-form Python solvers and open-sourced STFT audio and agent automation utilities inside <strong>The Fold (TF-14)</strong>.
        </p>
      </div>

      <div class="project-item">
        <div class="project-head">
          <span class="project-title">RETRO-TERM 80 &amp; 5-Part Research Compendium // Optical World Models &amp; Web Shaders</span>
          <span class="project-tag">[GOOGLE LABS &amp; NATGEO // 2026]</span>
        </div>
        <p class="project-desc">
          Selected as 1 of 19 featured tools on the official <span class="hl">Google Labs Flow Community Gallery</span> for <strong>RETRO-TERM 80</strong>, a browser-native GPU phosphor matrix and magnetic-tape processor built with HTML5/CSS/JS shaders. Published a <span class="hl">5-Part Research Compendium &amp; 6 Open-Source Gemini Notebook Vaults</span> on physical camera optics, earning organic recognition from BBC/PBS National Geographic Wildlife Cinematographer <strong>Vianet Djenguet</strong>.
        </p>
      </div>

      <div class="project-item is-cyan">
        <div class="project-head">
          <span class="project-title">Computer-Vision Pipeline &amp; Dual-Layer AI Concierge (DEE) // Sovereign Systems</span>
          <span class="project-tag">[CV + AIR-GAPPED RAG // ACTIVE OPS]</span>
        </div>
        <p class="project-desc">
          Built a local Python computer-vision suite executing planar homography perspective rectification, automated glass-reflection cleanup, studio compositing, and C2PA provenance signing with 100% subject pixel fidelity, paired with an air-gapped <strong>Gemini Notebook + Gemini 4</strong> 24/7 curatorial front desk prototype (<strong>front-desk.html</strong>) and strict client data sovereignty.
        </p>
      </div>
    </div>

    <div class="footer-wrap">
      <div class="footer-rule"><div class="f-petrol"></div><div class="f-orange"></div></div>
      <div class="footer-meta">
        <span>SYSTEM_NODE: 01 // MATTHEW_COLE_WYATT</span>
        <span class="right">NEVERRENDER LABS // SOLAR PETROL v6.0 // DEC 2026</span>
      </div>
    </div>
  </div>

  <!-- PAGE 2 -->
  <div class="page">
    <div>
      <div class="section-bar" style="margin-top: 0;">PROFESSIONAL EXPERIENCE &amp; INFRASTRUCTURE CHRONOLOGY</div>

      <div class="role-item is-lead">
        <div class="role-title">PRINCIPAL AI SYSTEMS ARCHITECT &amp; LEAD VISUAL DIRECTOR <span class="org">// NEVERRENDER LABS</span></div>
        <div class="role-meta">Founder, Lead Motion Editor &amp; Principal Systems Architect (Oceanside &amp; San Diego, CA) | 2025 - Present</div>
        <ul>
          <li>Direct narrative AI cinema, Adobe After Effects compositing (kinetic typography, 2.5D parallax, tracked composites), code-driven HTML5 Canvas / SVG / FFmpeg motion pipelines, C2PA optical grading (Lightroom / Photoshop), and 48 kHz Premiere Pro mastering across studio releases (<strong>46.9% organic YouTube Search reach</strong>).</li>
          <li>Engineered open-source Python zero-phase STFT audio repair scripts (<strong>stft_forensic_stem_repair.py</strong>, <strong>master_4stem_vocal_pocket.py</strong>) and local computer-vision pipelines for planar homography perspective rectification, studio compositing, and cryptographic provenance verification.</li>
          <li>Architected the D-Suite multi-agent fleet (Gemini 4 Carbon &amp; Neon across Antigravity IDE and Xeon Linux cloud agents) paired with dual-layer air-gapped Gemini Notebook reception vaults (DEE), living voice-corpus guardrails, and the zero-lag <strong>TERMINAL v6.0</strong> web switchboard.</li>
        </ul>
      </div>

      <div class="role-item is-eval">
        <div class="role-title">INDEPENDENT AI EVALUATION &amp; MULTIMODAL PIPELINE CONTRACTOR <span class="org">// REMOTE</span></div>
        <div class="role-meta">Frontier Multimodal Evaluation &amp; Systems Red-Teaming | June 2024 - Present</div>
        <ul>
          <li>Stress-test and evaluate frontier video, vision, audio, and reasoning models across temporal character continuity, motion physics, browser actuation, prompt adherence, and token efficiency backed by deterministic Python verification.</li>
          <li>Operate a WireGuard-isolated AMD Ryzen 7 6800U workstation running multi-track audio/video diagnostics, parallel FFmpeg media chunking, STFT spectral waveform verification, and cloud-decoupled generative media workflows.</li>
        </ul>
      </div>

      <div class="role-item">
        <div class="role-title">CARE LOGISTICS &amp; COMPLIANCE SYSTEMS COORDINATOR <span class="org">// OCEANSIDE, CA</span></div>
        <div class="role-meta">Family Caregiver &amp; Authorized Representative | 2011 - 2024</div>
        <ul>
          <li>Directed 13 years of household operations, fiduciary accounting, and multi-agency benefit coordination across county CalSAWS and state MEDS regulatory frameworks.</li>
          <li>Built structured audio-to-text transcription and audit logging pipelines to verify care-plan compliance, compiling 113-page clinical-legal evidence dockets and coordinating high-acuity crisis de-escalation.</li>
        </ul>
      </div>

      <div class="role-item">
        <div class="role-title">RETAIL OPERATIONS, COURIER &amp; LOGISTICS SPECIALIST <span class="org">// TARGET, UBER, SCHNUCKS</span></div>
        <div class="role-meta">Midwest Division | May 2021 - June 2024</div>
        <ul>
          <li>Sustained top-tier service ratings and fulfillment velocity through structured inventory auditing, register balancing, calm customer de-escalation, and time-critical route optimization.</li>
        </ul>
      </div>

      <div class="role-item">
        <div class="role-title">FIELD SERVICE SPECIALIST II <span class="org">// DISH NETWORK</span></div>
        <div class="role-meta">San Diego, CA &amp; Saint Charles, MO | May 2007 - February 2009</div>
        <ul>
          <li>Managed autonomous daily field routes completing NEC-compliant electrical installations, line-of-sight RF diagnostics, and on-site hardware repairs that eliminated repeat dispatches.</li>
        </ul>
      </div>

      <div class="role-item">
        <div class="role-title">ATM LEAD &amp; SECURE LOGISTICS <span class="org">// LOOMIS, FARGO &amp; CO.</span></div>
        <div class="role-meta">San Diego, CA &amp; Ballwin, MO | September 2003 - February 2007</div>
        <ul>
          <li>Commanded Federal Reserve cash transit, dual-custody vault balancing, commercial ATM electromechanical diagnostics and modular repairs, and new-hire audit training under strict federal chain-of-custody regulations.</li>
        </ul>
      </div>

      <div class="verify-box">
        <div class="verify-title">VERIFICATION ENDPOINTS &amp; PRODUCTION ARCHITECTURE (TERMINAL v6.0 // SOLAR PETROL)</div>
        <ul>
          <li><strong>Periodic Switchboard:</strong> <span class="link">renderwithoutcode.com</span> | <span class="link">area-33/</span> | <span class="link">club-19/</span> | <span class="link">si-14/</span> | <span class="link">the-fold/</span> | <span class="link">in-the-works.html</span></li>
          <li><strong>Shipped AI Cinema &amp; Google Labs:</strong> <span class="link">youtu.be/WK-aAoh7Vpg</span> | <span class="link">youtu.be/WeXq97CMTcQ</span> | <span class="link">Google Labs (RETRO-TERM 80)</span></li>
          <li><strong>Hydrogen Ops (H-1) &amp; Vaults:</strong> <span class="link">h-1/</span> | <span class="link">front-desk.html</span> | <span class="link">card/</span> | <span class="link">resume.html</span> | <span class="link">notebook-research.html</span></li>
          <li><strong>Sovereign Compute:</strong> Tiny Hyperion (AMD Ryzen 7 6800U) + Xeon Cloud // WireGuard VPN | C2PA Provenance + Air-Gapped RAG</li>
        </ul>
      </div>
    </div>

    <div class="footer-wrap">
      <div class="footer-rule"><div class="f-petrol"></div><div class="f-orange"></div></div>
      <div class="footer-meta">
        <span>SYSTEM_NODE: 02 // MATTHEW_COLE_WYATT</span>
        <span class="right">NEVERRENDER LABS // SOLAR PETROL v6.0 // DEC 2026</span>
      </div>
    </div>
  </div>

</body>
</html>
"""


def find_browser() -> str:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    for name in ("chrome", "google-chrome", "chromium", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError("No Chromium-based browser found for --print-to-pdf.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Compile NeverRender Labs Solar Petrol v6.0 Resume PDF.")
    parser.add_argument(
        "--out",
        default=str(
            pathlib.Path(__file__).resolve().parents[2]
            / "NEVERRENDER_LABS_WEBSITE"
            / "Matthew_Cole_Wyatt_NeverRender_Labs_Resume.pdf"
        ),
        help="Output PDF file path.",
    )
    args = parser.parse_args()

    out_path = pathlib.Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    browser = find_browser()

    with tempfile.TemporaryDirectory() as tmp:
        html_path = pathlib.Path(tmp) / "solar_petrol_v6_resume.html"
        html_path.write_text(RESUME_HTML, encoding="utf-8")
        file_url = html_path.as_uri()

        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-pdf-header-footer",
            f"--print-to-pdf={out_path}",
            file_url,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0 or not out_path.exists():
            print("PDF compilation failed:", result.stderr, file=sys.stderr)
            return 1

    print(f"Built Solar Petrol v6.0 PDF -> {out_path} ({out_path.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
