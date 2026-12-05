// Use Django's login page and include the browser-only design fragment.
export function loginReturnUrl(href, current) {
  const login = new URL(href, current.origin);
  login.searchParams.set('next', current.pathname + current.search + current.hash);
  return login.href;
}
document.querySelectorAll('[data-designer-login]').forEach((link) => {
  link.addEventListener('click', (event) => {
    event.preventDefault();
    window.location.assign(loginReturnUrl(link.href, window.location));
  });
});
