// Language: the source text is English, other languages are in /locales/<code>.json. The dictionary is loaded before the other modules run (top-level await).
// t('Save')                      -> translation, otherwise the English
// t('Hello {name}', { name })    -> placeholders
// t('Order##part status')        -> what follows ## is context for the translator only; it is not shown on screen
// tn('{n} part', '{n} parts', n) -> singular/plural by count; in the dictionary the key is the plural form, the value is a text or [singular, plural]
export const LANGS = { en: 'English', tr: 'Türkçe', de: 'Deutsch', es: 'Español', fr: 'Français' };
const saved = () => { try { return localStorage.getItem('pp-lang') || ''; } catch { return ''; } };
const pick = () => [saved(), ...(navigator.languages || [navigator.language || ''])].map(l => String(l).slice(0, 2).toLowerCase()).find(l => LANGS[l]) || 'en';
export const lang = pick();
// for toLocaleString, localeCompare etc.: the browser's full locale (e.g. en-GB) if it matches the chosen language, otherwise the language code
export const loc = (navigator.languages || []).find(l => String(l).toLowerCase().startsWith(lang)) || lang;
let D = {};
if (lang !== 'en') D = await fetch(`/locales/${lang}.json`).then(r => r.ok ? r.json() : {}).catch(() => ({}));
document.documentElement.lang = lang;
document.cookie = `dil=${lang}; Path=/; Max-Age=31536000; Secure; SameSite=Lax`; // the server learns the language for errors and notifications from here
const fill = (s, v) => v ? s.replace(/\{(\w+)\}/g, (m, k) => k in v ? v[k] : m) : s;
const plain = k => k.split('##')[0];
const rules = new Intl.PluralRules(lang);
export function t(key, vars) { const e = D[key]; return fill(Array.isArray(e) ? e[e.length - 1] : e || plain(key), vars); }
export function tn(one, other, n, vars) {
  const e = D[other], single = rules.select(n) === 'one';
  return fill(Array.isArray(e) ? e[single ? 0 : e.length - 1] : e || plain(single ? one : other), { n, ...vars });
}
// index.html: the text of an element with data-i is translated, and so are the attributes listed in data-ia="placeholder title".
export function apply(root = document) {
  for (const e of root.querySelectorAll('[data-i]')) e.textContent = t(e.dataset.i || e.textContent);
  for (const e of root.querySelectorAll('[data-ia]')) for (const a of e.dataset.ia.split(' ')) if (e.hasAttribute(a)) e.setAttribute(a, t(e.getAttribute(a)));
}
export function setLang(l) { try { localStorage.setItem('pp-lang', l); } catch { /* private window */ } location.reload(); }
export function picker() {
  const s = document.createElement('select'); s.className = 'dilsec'; s.setAttribute('aria-label', 'Language');
  for (const [k, v] of Object.entries(LANGS)) s.append(new Option(v, k, false, k === lang));
  s.onchange = () => setLang(s.value);
  return s;
}
apply();
