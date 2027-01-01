/* Slots: the places in a component where what stands between its tags is shown. Components ask what came to a place, and
 * show headings, buttons and cards only once "slotchange" has told them that there is something. */
const nameOf = (e, k) => e.getAttribute && e.getAttribute(k) || '';

/** What is shown at a slot, without what stands in it for when nothing comes. */
export function shownAt(slot) {
  const root = slot.getRootNode && slot.getRootNode(), host = root && root.host;
  if (!host) return [];
  const name = nameOf(slot, 'name');
  for (const s of root.querySelectorAll('slot')) if (nameOf(s, 'name') === name) { if (s !== slot) return []; break; }      // the first of a name gets it all
  return [...host.childNodes].filter(c => (c.nodeType === 1 || c.nodeType === 3) && nameOf(c, 'slot') === name);
}
const flat = slot => {
  const own = shownAt(slot);
  return (own.length ? own : [...slot.childNodes].filter(c => c.nodeType === 1 || c.nodeType === 3))
    .flatMap(c => c.localName === 'slot' && c.getRootNode().host ? flat(c) : [c]);
};

export function addSlots(document, { rootOf, fire }) {
  const P = Object.getPrototypeOf(document.createElement('slot')), known = new WeakMap();
  const method = (k, value) => Object.defineProperty(P, k, { configurable: true, writable: true, value });
  method('assignedNodes', function assignedNodes(o) { return o && o.flatten ? (this.getRootNode().host ? flat(this) : []) : shownAt(this); });
  method('assignedElements', function assignedElements(o) { return this.assignedNodes(o).filter(n => n.nodeType === 1); });
  Object.defineProperty(P, 'name', { configurable: true, enumerable: true, get() { return nameOf(this, 'name'); }, set(v) { this.setAttribute('name', v); } });
  let used = false;
  return {
    used() { used = true; },
    /** After changes to the page: tell the slots that got something else. */
    look(records) {
      if (!used) return;
      const roots = new Set(), add = r => r && r.host && roots.add(r);
      for (const r of records) {
        const t = r.target;
        if (r.type === 'childList') {
          if (t.nodeType === 1) add(rootOf(t));
          for (const n of r.addedNodes) if (n.nodeType === 1 && (n.localName === 'slot' || n.querySelector('slot'))) { add(n.getRootNode()); break; }
        } else if (r.attributeName === 'slot') { if (t.parentNode && t.parentNode.nodeType === 1) add(rootOf(t.parentNode)); }
        else if (r.attributeName === 'name' && t.localName === 'slot') add(t.getRootNode());
      }
      const tell = [];
      for (const root of roots) for (const slot of root.querySelectorAll('slot')) {
        const now = shownAt(slot), was = known.get(slot) || [];
        if (now.length === was.length && now.every((n, i) => n === was[i])) continue;
        known.set(slot, now); tell.push(slot);
      }
      for (const slot of tell) fire(slot, 'slotchange', { bubbles: true });
    },
  };
}
