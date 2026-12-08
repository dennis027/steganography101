import { Component } from '@angular/core';
import { RouterLink, Routes } from '@angular/router';
import { authGuard, landingGuard, roleGuard } from './core/guards';
import { MODULES } from './core/modules';

@Component({
  selector: 'app-forbidden',
  imports: [RouterLink],
  template: `<div class="panel" style="max-width:560px"><span class="badge danger">403</span><h1>Not permitted</h1>
    <p class="muted">Your role does not grant access to this module. The attempt has not changed anything.</p>
    <a routerLink="/dashboard" class="btn">Back to dashboard</a></div>`,
})
class Forbidden {}

const planned = MODULES.filter((m) => m.status === 'planned').map((m) => ({
  path: m.path,
  loadComponent: () => import('./features/planned/planned').then((x) => x.Planned),
  data: { modulePath: m.path },
}));

export const routes: Routes = [
  { path: '', pathMatch: 'full', canActivate: [landingGuard],
    loadComponent: () => import('./features/landing/landing').then((m) => m.Landing) },
  { path: 'login', loadComponent: () => import('./features/login/login').then((m) => m.Login) },
  {
    path: '',
    loadComponent: () => import('./layout/shell').then((m) => m.Shell),
    canActivate: [authGuard],
    children: [
      { path: 'dashboard', loadComponent: () => import('./features/dashboard/dashboard').then((m) => m.Dashboard) },
      { path: 'stego/embed', canActivate: [roleGuard('OPERATOR')],
        loadComponent: () => import('./features/stego-image/embed').then((m) => m.Embed) },
      { path: 'stego/audio', canActivate: [roleGuard('OPERATOR')], data: { media: 'audio' },
        loadComponent: () => import('./features/stego-image/embed').then((m) => m.Embed) },
      { path: 'stego/audio/extract', canActivate: [roleGuard('OPERATOR', 'INVESTIGATOR')], data: { media: 'audio' },
        loadComponent: () => import('./features/stego-image/extract').then((m) => m.Extract) },
      { path: 'stego/video', canActivate: [roleGuard('OPERATOR')], data: { media: 'video' },
        loadComponent: () => import('./features/stego-image/embed').then((m) => m.Embed) },
      { path: 'stego/video/extract', canActivate: [roleGuard('OPERATOR', 'INVESTIGATOR')], data: { media: 'video' },
        loadComponent: () => import('./features/stego-image/extract').then((m) => m.Extract) },
      { path: 'stego/compare', canActivate: [roleGuard('OPERATOR')],
        loadComponent: () => import('./features/stego-image/compare').then((m) => m.Compare) },
      { path: 'stego/robustness', canActivate: [roleGuard('OPERATOR')],
        loadComponent: () => import('./features/stego-image/robustness').then((m) => m.Robustness) },
      { path: 'stego/extract', canActivate: [roleGuard('OPERATOR', 'INVESTIGATOR')],
        loadComponent: () => import('./features/stego-image/extract').then((m) => m.Extract) },
      { path: 'stego/text', canActivate: [roleGuard('OPERATOR', 'INVESTIGATOR')],
        loadComponent: () => import('./features/tools/text-stego').then((m) => m.TextStego) },
      { path: 'tools', canActivate: [roleGuard('OPERATOR', 'INVESTIGATOR')],
        loadComponent: () => import('./features/tools/tools').then((m) => m.Tools) },
      { path: 'analysis/batch', canActivate: [roleGuard('INVESTIGATOR', 'OPERATOR')],
        loadComponent: () => import('./features/analysis/batch').then((m) => m.Batch) },
      { path: 'analysis/batch/:id', canActivate: [roleGuard('INVESTIGATOR', 'OPERATOR')],
        loadComponent: () => import('./features/analysis/batch').then((m) => m.Batch) },
      { path: 'analysis', canActivate: [roleGuard('INVESTIGATOR', 'OPERATOR')],
        loadComponent: () => import('./features/analysis/analysis').then((m) => m.Analysis) },
      { path: 'ml', canActivate: [roleGuard('INVESTIGATOR')],
        loadComponent: () => import('./features/ml/ml').then((m) => m.Ml) },
      { path: 'cases', canActivate: [roleGuard('INVESTIGATOR', 'AUDITOR', 'ADMIN')],
        loadComponent: () => import('./features/cases/cases').then((m) => m.Cases) },
      { path: 'cases/:id', canActivate: [roleGuard('INVESTIGATOR', 'AUDITOR', 'ADMIN')],
        loadComponent: () => import('./features/cases/case-detail').then((m) => m.CaseDetailPage) },
      { path: 'evidence/:id', canActivate: [roleGuard('INVESTIGATOR', 'AUDITOR', 'ADMIN')],
        loadComponent: () => import('./features/cases/evidence-detail').then((m) => m.EvidenceDetailPage) },
      { path: 'hashsets', canActivate: [roleGuard('INVESTIGATOR', 'AUDITOR', 'ADMIN')],
        loadComponent: () => import('./features/hashsets/hashsets').then((m) => m.HashSets) },
      { path: 'hashsets/:id', canActivate: [roleGuard('INVESTIGATOR', 'AUDITOR', 'ADMIN')],
        loadComponent: () => import('./features/hashsets/hashsets').then((m) => m.HashSets) },
      { path: 'account', loadComponent: () => import('./features/account/account').then((m) => m.Account) },
      { path: 'operations', loadComponent: () => import('./features/operations/operations').then((m) => m.Operations) },
      { path: 'operations/:id', loadComponent: () => import('./features/operations/operations').then((m) => m.OperationDetail) },
      { path: 'audit', canActivate: [roleGuard('AUDITOR', 'ADMIN')],
        loadComponent: () => import('./features/audit/audit').then((m) => m.Audit) },
      { path: 'health', canActivate: [roleGuard('ADMIN')],
        loadComponent: () => import('./features/health/health').then((m) => m.Health) },
      { path: 'settings', canActivate: [roleGuard('ADMIN')],
        loadComponent: () => import('./features/settings/settings').then((m) => m.Settings) },
      { path: 'forbidden', component: Forbidden },
      ...planned,
      { path: '**', redirectTo: 'dashboard' },
    ],
  },
];
