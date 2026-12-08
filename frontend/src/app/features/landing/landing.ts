import { Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MODULES, ModuleDef } from '../../core/modules';
import { ThemeService } from '../../core/theme.service';
import { Icon } from '../../shared/icon';

const SHOWCASE: ModuleDef['group'][] = ['Steganography', 'Analysis', 'Forensics'];

/** Security controls that are actually implemented (each maps to code and tests in the repo). */
export const SECURITY = [
  { icon: 'lock', title: 'Authenticated encryption', text: 'Payloads are sealed with AES-256-GCM under an Argon2id-derived key. Passwords are never stored or logged.' },
  { icon: 'audit', title: 'Tamper-evident audit log', text: 'Every security-relevant action is appended to a SHA-256 hash chain that anyone with the auditor role can verify.' },
  { icon: 'cases', title: 'Chain of custody', text: 'Evidence keeps its registered SHA-256; originals are re-hashed nightly and a mismatch alerts the case lead.' },
  { icon: 'key', title: 'Two-factor sign-in', text: 'TOTP authenticator codes with single-use recovery codes, session management and scoped API tokens.' },
  { icon: 'shield', title: 'Least privilege', text: 'Four roles, per-case membership and a database role that can only append to audit and custody tables.' },
  { icon: 'analysis', title: 'Honest results', text: 'Steganalysis reports graded indications with their limits and error rates, never certainty.' },
];

const STEPS = [
  { n: 1, title: 'Hide or inspect', text: 'Embed an encrypted message in an image, audio, video or text, or upload a suspect file for analysis.' },
  { n: 2, title: 'Measure', text: 'Compare algorithms by capacity, PSNR/SSIM and detectability; screen batches with chi-square, RS, SPA and a calibrated classifier.' },
  { n: 3, title: 'Prove', text: 'Register evidence with fixed hashes, record findings and export hash-anchored PDF/JSON reports and CSV registers.' },
];

@Component({
  selector: 'app-landing',
  imports: [RouterLink, Icon],
  template: `
    <header class="nav">
      <a class="brand" routerLink="/" aria-label="Umbra home"><span class="logo" aria-hidden="true">U</span><strong>Umbra</strong></a>
      <nav aria-label="Page sections">
        <a href="#features">Features</a><a href="#security">Security</a><a href="#how">How it works</a>
      </nav>
      <span class="spacer"></span>
      <button class="btn icon" type="button" (click)="theme.toggle()"
              [attr.aria-label]="theme.theme() === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'">
        <app-icon [name]="theme.theme() === 'dark' ? 'sun' : 'moon'" /></button>
      <a class="btn primary" routerLink="/login" data-testid="landing-signin">Sign in</a>
    </header>

    <main>
      <section class="hero">
        <span class="badge accent">Steganography · Steganalysis · Media forensics</span>
        <h1>Hide, detect and prove hidden data, in one auditable workspace.</h1>
        <p class="lead">Umbra lets security teams embed encrypted payloads in images, audio, video and text, screen
          suspect media with statistical and machine-learning steganalysis, and carry findings through a chain of
          custody to a verifiable report.</p>
        <div class="row cta">
          <a class="btn primary lg" routerLink="/login">Sign in to Umbra <app-icon name="arrow" [size]="18" /></a>
          <a class="btn outline lg" href="#features">Explore the features</a>
        </div>
        <p class="muted small">Self-hosted. Accounts are created by your administrator.</p>
      </section>

      <section id="features" class="section">
        <h2>Everything an investigation needs</h2>
        <p class="muted sub">{{ available().length }} working modules. Each one below is live in this installation.</p>
        @for (g of groups(); track g.name) {
          <h3 class="group">{{ g.name }}</h3>
          <div class="cards">
            @for (m of g.items; track m.path) {
              <article class="card">
                <span class="tile"><app-icon [name]="m.icon" [size]="20" /></span>
                <h4>{{ m.label }}</h4>
                <p>{{ m.description }}</p>
              </article>
            }
          </div>
        }
      </section>

      <section id="security" class="section">
        <h2>Built for evidence, not just experiments</h2>
        <p class="muted sub">Controls you can check in the audit log and the source, not marketing claims.</p>
        <div class="cards three">
          @for (s of security; track s.title) {
            <article class="card">
              <span class="tile"><app-icon [name]="s.icon" [size]="20" /></span>
              <h4>{{ s.title }}</h4><p>{{ s.text }}</p>
            </article>
          }
        </div>
      </section>

      <section id="how" class="section">
        <h2>How it works</h2>
        <ol class="steps">
          @for (s of steps; track s.n) {
            <li><span class="num">{{ s.n }}</span><div><h4>{{ s.title }}</h4><p>{{ s.text }}</p></div></li>
          }
        </ol>
      </section>

      <section class="section final">
        <h2>Ready to start?</h2>
        <p class="muted">Sign in with the account your administrator gave you. New here? Ask them for access.</p>
        <a class="btn primary lg" routerLink="/login">Sign in</a>
      </section>
    </main>

    <footer class="foot muted small">
      <span>Umbra · authorised use only · all actions are audited</span>
    </footer>
  `,
  styles: `
    :host { display: block; min-height: 100vh; background:
      radial-gradient(1200px 500px at 50% -120px, var(--accent-dim), transparent 70%), var(--bg-0); }
    .nav { display: flex; align-items: center; gap: 18px; padding: 16px clamp(16px, 5vw, 64px); position: sticky; top: 0; z-index: 5;
      background: color-mix(in srgb, var(--bg-0) 82%, transparent); backdrop-filter: blur(8px); border-bottom: 1px solid var(--line); }
    .brand { display: flex; align-items: center; gap: 10px; color: var(--text-0); text-decoration: none; font-size: 19px; }
    .logo { display: grid; place-items: center; width: 34px; height: 34px; border-radius: 9px;
      background: linear-gradient(135deg, var(--accent), #6d5cf6); color: #fff; font-weight: 700; }
    nav { display: flex; gap: 20px; }
    nav a { color: var(--text-1); font-weight: 500; }
    main { max-width: 1160px; margin: 0 auto; padding: 0 clamp(16px, 5vw, 48px); }
    .hero { text-align: center; padding: clamp(48px, 10vh, 110px) 0 56px; display: flex; flex-direction: column; align-items: center; gap: 18px; }
    .hero h1 { font-size: clamp(32px, 5vw, 54px); line-height: 1.08; letter-spacing: -0.02em; max-width: 880px; margin: 0; }
    .lead { font-size: 18px; color: var(--text-1); max-width: 760px; margin: 0; line-height: 1.6; }
    .cta { justify-content: center; gap: 12px; }
    .lg { padding: 12px 20px; font-size: 15px; }
    .section { padding: 56px 0; border-top: 1px solid var(--line); }
    .section h2 { font-size: 30px; letter-spacing: -0.01em; margin: 0 0 6px; text-align: center; }
    .sub { text-align: center; margin: 0 0 28px; }
    .group { margin: 26px 0 12px; color: var(--text-2); font-size: 13px; text-transform: uppercase; letter-spacing: .08em; }
    .cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 16px; }
    .cards.three { grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); }
    .card { background: var(--bg-1); border: 1px solid var(--line); border-radius: 14px; padding: 20px; box-shadow: var(--shadow); }
    .card h4 { margin: 12px 0 6px; font-size: 16px; }
    .card p { margin: 0; color: var(--text-1); font-size: 14px; line-height: 1.55; }
    .tile { display: grid; place-items: center; width: 40px; height: 40px; border-radius: 10px; background: var(--accent-dim); color: var(--accent-text); }
    .steps { list-style: none; padding: 0; margin: 24px auto 0; max-width: 760px; display: flex; flex-direction: column; gap: 18px; }
    .steps li { display: flex; gap: 16px; align-items: flex-start; }
    .steps h4 { margin: 2px 0 4px; } .steps p { margin: 0; color: var(--text-1); }
    .num { flex: none; width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center; font-weight: 700;
      background: var(--accent); color: var(--on-accent); }
    .final { text-align: center; display: flex; flex-direction: column; align-items: center; gap: 12px; }
    .foot { text-align: center; padding: 26px; border-top: 1px solid var(--line); }
    @media (max-width: 720px) { nav { display: none; } }
  `,
})
export class Landing {
  protected readonly theme = inject(ThemeService);
  protected readonly security = SECURITY;
  protected readonly steps = STEPS;
  protected readonly available = computed(() => MODULES.filter((m) => m.status === 'available' && SHOWCASE.includes(m.group)));
  protected readonly groups = computed(() =>
    SHOWCASE.map((name) => ({ name, items: this.available().filter((m) => m.group === name) })).filter((g) => g.items.length));
}
