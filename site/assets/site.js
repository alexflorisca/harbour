// Download links live here (files in site/downloads/, and GitHub's newest release for Android), so they can be pointed somewhere else in one place.
const DOWNLOADS = {
  mac: 'downloads/Harbour.dmg',
  windows: 'downloads/Harbour-Setup-x64.exe',
  windowsArm: 'downloads/Harbour-Setup-arm64.exe',
  deb: 'downloads/Harbour-x64.deb',
  debArm: 'downloads/Harbour-arm64.deb',
  rpm: 'downloads/Harbour-x64.rpm',
  rpmArm: 'downloads/Harbour-arm64.rpm',
  flatpak: 'downloads/Harbour-x64.flatpak',
  flatpakArm: 'downloads/Harbour-arm64.flatpak',
  android: 'https://github.com/alexflorisca/harbour/releases/latest/download/Harbour.apk',
};

document.querySelectorAll('[data-download]').forEach((a) => {
  a.href = DOWNLOADS[a.dataset.download];
  a.setAttribute('download', '');
});

// Mark the app for the visitor's own device.
const device = navigator.userAgent.match(/android|windows|linux/i)?.[0].toLowerCase() ?? 'mac';
const suggested = document.querySelector(`[data-platform="${/android/i.test(navigator.userAgent) ? 'android' : device}"]`);
if (suggested) suggested.classList.add('suggested');

const year = document.getElementById('year');
if (year) year.textContent = new Date().getFullYear();

// Sticky nav hairline once the page scrolls.
const nav = document.getElementById('nav');
const onScroll = () => nav && nav.classList.toggle('scrolled', window.scrollY > 8);
addEventListener('scroll', onScroll, { passive: true });
onScroll();

// Reveal sections as they arrive.
const io = new IntersectionObserver((entries) => {
  for (const e of entries) {
    if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
  }
}, { threshold: 0.15, rootMargin: '0px 0px -40px 0px' });
document.querySelectorAll('.reveal').forEach((el) => io.observe(el));

// Hero: settle the window, then the phone.
const stage = document.getElementById('stage');
if (stage) requestAnimationFrame(() => setTimeout(() => stage.classList.add('in'), 120));
