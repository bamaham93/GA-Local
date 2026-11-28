// Structure kinds and "models" (reusable named starting points).
//
// A design is what one customer is building right now: { kind, ...options }.
// A model is a named design saved for reuse: { schema, kind, name, base }.
// Converting between the two is lossless in both directions, so a model can be
// opened as a 3D design and any 3D design can be saved back as a model.
//
// `kind` keeps this open to other structures later (pergolas, gazebos, ...).
// Add an entry to STRUCTURES to teach the designer a new kind.

export const SCHEMA = 1;

export const STRUCTURES = {
  shed: { label: 'Shed', transient: ['notes'] },
};

export const kindOf = (design) => (design && STRUCTURES[design.kind] ? design.kind : 'shed');

/** Save a 3D design as a model. Per-customer fields (e.g. notes) are left out. */
export function designToModel(design, name) {
  const kind = kindOf(design);
  const base = structuredClone(design);
  for (const key of STRUCTURES[kind].transient) delete base[key];
  base.kind = kind;
  return { schema: SCHEMA, kind, name: String(name || '').trim(), base };
}

/** Open a model as a fresh 3D design. `defaults` supplies anything the model leaves out. */
export function modelToDesign(model, defaults = {}) {
  if (!model || !model.base) throw new Error('Not a model');
  if (model.schema > SCHEMA) throw new Error('This model was made by a newer version');
  const kind = kindOf({ kind: model.kind });
  return { ...structuredClone(defaults), ...structuredClone(model.base), kind };
}
