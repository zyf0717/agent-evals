const themePreference = matchMedia('(prefers-color-scheme: dark)');
const announceTheme = () => document.dispatchEvent(new Event('chart-theme-change'));
themePreference.addEventListener('change', announceTheme);

if (window.parent !== window) {
  window.addEventListener('message', ({source, data}) => {
    if (source !== window.parent || !['light', 'dark'].includes(data?.hard51Theme)) return;
    document.documentElement.style.colorScheme = data.hard51Theme;
    announceTheme();
  });
  new ResizeObserver(() => {
    const height = Math.ceil(document.body.getBoundingClientRect().height);
    window.parent.postMessage({hard51Height: height}, '*');
  }).observe(document.body, {box: 'border-box'});
}
