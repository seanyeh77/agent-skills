// Navigation direction for view-transitions.css: sets <html data-nav-dir="forward|back"> before the route
// resolves, so the ::view-transition-* rules can slide content the right way.
//
// Copy to the deck's utils/nav-dir.ts and call it from setup/main.ts:
//   import { defineAppSetup } from '@slidev/types'
//   import { trackNavDir } from '../utils/nav-dir'
//   export default defineAppSetup(({ router }) => { trackNavDir(router) })
// (a deck that also uses the accent picker keeps its applyAccent() call in the same setup).
import type { Router } from 'vue-router'

export function trackNavDir(router: Router) {
  router.beforeEach((to, from) => {
    const a = Number(from.params.no), b = Number(to.params.no)
    if (Number.isFinite(a) && Number.isFinite(b) && a !== b)
      document.documentElement.dataset.navDir = b > a ? 'forward' : 'back'
  })
}
