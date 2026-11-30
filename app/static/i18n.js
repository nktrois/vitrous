// Interface language. The app is written in French; in English mode every text node
// and label attribute is translated from self.VITROUS_EN as the page builds it.
(function () {
  'use strict';
  const STORAGE = 'vitrous-lang';
  const ATTRIBUTES = ['placeholder', 'aria-label', 'title', 'alt'];

  function preferred() {
    try {
      const saved = localStorage.getItem(STORAGE);
      if (saved === 'fr' || saved === 'en') return saved;
    } catch (error) { /* storage disabled */ }
    const first = (navigator.languages && navigator.languages[0]) || navigator.language || 'en';
    return /^fr\b/i.test(first) ? 'fr' : 'en';
  }

  const lang = preferred();
  self.VITROUS_LANG = lang;
  self.VITROUS_LOCALE = lang === 'en' ? 'en-GB' : 'fr-FR';
  document.documentElement.lang = lang;
  self.vitrousSetLanguage = function (value) {
    try { localStorage.setItem(STORAGE, value); } catch (error) { /* storage disabled */ }
    location.reload();
  };

  function bindSwitch() {
    const button = document.getElementById('lang-button');
    if (!button) return;
    button.textContent = lang === 'en' ? 'FR' : 'EN';
    button.setAttribute('aria-label', lang === 'en' ? 'Passer en français' : 'Switch to English');
    button.title = button.getAttribute('aria-label');
    button.addEventListener('click', () => self.vitrousSetLanguage(lang === 'en' ? 'fr' : 'en'));
  }
  document.addEventListener('DOMContentLoaded', bindSwitch);

  const dictionary = self.VITROUS_EN;
  self.vitrousT = text => text;
  if (lang !== 'en' || !dictionary) return;

  const exact = new Map(), patterns = [], fragments = [];
  const escape = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  for (const [french, english] of Object.entries(dictionary)) {
    if (/\{\d+\}/.test(french)) {
      const parts = french.split(/\{(\d+)\}/), order = [];
      let source = '';
      parts.forEach((part, index) => {
        if (index % 2) { order.push(Number(part)); source += '([\\s\\S]*?)'; } else source += escape(part);
      });
      patterns.push({re: new RegExp('^' + source + '$'), order, english, weight: french.replace(/\{\d+\}/g, '').length});
    } else {
      exact.set(french, english);
      if (french.length >= 12) fragments.push([french, english]);
    }
  }
  patterns.sort((a, b) => b.weight - a.weight);
  fragments.sort((a, b) => b[0].length - a[0].length);

  function translate(text) {
    if (typeof text !== 'string') return text;
    const match = /^(\s*)([\s\S]*?)(\s*)$/.exec(text), core = match[2];
    if (!core || !/[A-Za-zÀ-ÿ]/.test(core)) return text;
    let out = exact.get(core);
    if (out === undefined) {
      for (const pattern of patterns) {
        const found = pattern.re.exec(core);
        if (!found) continue;
        out = pattern.english.replace(/\{(\d+)\}/g, (_, index) => {
          const value = found[pattern.order.indexOf(Number(index)) + 1] ?? '';
          return exact.get(value.trim()) ?? value;
        });
        break;
      }
    }
    // Labels joined with " · " are translated piece by piece.
    if (out === undefined && core.includes(' · ')) {
      const parts = core.split(' · '), translated = parts.map(part => translate(part));
      if (translated.some((part, index) => part !== parts[index])) out = translated.join(' · ');
    }
    // Sentences glued together in code: replace the known pieces.
    if (out === undefined && /[À-ÿ’]/.test(core)) {
      let result = core, changed = false;
      for (const [french, english] of fragments) {
        if (result.includes(french)) { result = result.split(french).join(english); changed = true; }
      }
      if (changed) out = result;
    }
    return out === undefined ? text : match[1] + out + match[3];
  }
  self.vitrousT = translate;

  const skipped = element => element && element.closest && element.closest('script,style,textarea,[translate="no"]');

  function one(node) {
    if (node.nodeType === 3) {
      if (skipped(node.parentElement)) return;
      const value = translate(node.data);
      if (value !== node.data) node.data = value;
      return;
    }
    if (node.nodeType !== 1 || skipped(node)) return;
    for (const name of ATTRIBUTES) {
      const current = node.getAttribute(name);
      if (current) {
        const value = translate(current);
        if (value !== current) node.setAttribute(name, value);
      }
    }
    if (node.tagName === 'INPUT' && /^(button|submit)$/i.test(node.type) && node.value) {
      const value = translate(node.value);
      if (value !== node.value) node.value = value;
    }
  }

  function walk(root) {
    one(root);
    if (root.nodeType !== 1 && root.nodeType !== 9) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) one(walker.currentNode);
  }

  new MutationObserver(records => {
    for (const record of records) {
      if (record.type === 'childList') record.addedNodes.forEach(walk);
      else one(record.target);
    }
  }).observe(document.documentElement, {childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRIBUTES});
  walk(document.documentElement);
  document.addEventListener('DOMContentLoaded', () => walk(document.documentElement));

  // Notifications built by the app outside the page.
  if (self.Notification) {
    const Native = self.Notification;
    const Wrapped = function (title, options) {
      const copy = Object.assign({}, options);
      if (copy.body) copy.body = translate(copy.body);
      return new Native(translate(title), copy);
    };
    Wrapped.prototype = Native.prototype;
    Object.defineProperty(Wrapped, 'permission', {get: () => Native.permission});
    Wrapped.requestPermission = (...args) => Native.requestPermission(...args);
    self.Notification = Wrapped;
  }
})();
