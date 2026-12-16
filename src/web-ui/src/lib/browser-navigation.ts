// A full-page navigation, for leaving the app (e.g. to an identity provider).
// Its own module so tests can replace it: jsdom does not implement navigation
// and its `window.location` cannot be stubbed.
export function redirectBrowserTo(url: string): void {
  window.location.assign(url);
}
