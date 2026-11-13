// Pure routing rules for the shell (tested in app.test.mjs).
export const APP_NAMES = ["home", "music", "clock", "zoro", "weather", "world", "focus", "apps", "launcher"];

export function routeFromHash(hash) {
  const name = (hash || "").replace(/^#\/?/, "").split(/[/?]/)[0];
  return APP_NAMES.includes(name) ? name : "home";
}

/** What Android back does: leave an app for Home; on Home, swallow it so the launcher never exits. */
export function backTarget(route) {
  return route === "home" ? null : "home";
}

/** Android back with the app asked first (e.g. Music closes an open panel): where to go, or null to stay. */
export const backAction = (route, appHandled) => (appHandled ? null : backTarget(route));
