// Turns a design into the settings buildShed draws from. The Designer and Load Review both use this,
// so a shed looks the same in each.
import { DEFAULT_STYLE, GARAGE_COLORS, STYLES } from './data.js';
import { colorValueOf } from './colors.js';
import { defaultWalls, hasGarage } from './openings.js';
import { wallHeights } from './settings.js';

export const DEFAULT_DESIGN = {
  category: 'all', style: DEFAULT_STYLE, width: 10, length: 16,
  dormer: 'none', sidingMaterial: 'paint', siding: 'panel', trimLevel: 'signature', porch: false, wallRaise: 0, roof: 'shingles', buildOnSite: false,
  garageDoor: { style: 'standard', panel: 'sp', windows: 'none', color: 'white' },
  vents: { gable: 'none', ridge: false, cupola: 'none', copper: false },
  shutters: false, windowOptionsVersion: 2,
  walls: defaultWalls(16, 10, false, false, true),
  colors: { siding: 'paint:IrOre', trim: 'paint:LGray', roof: 'roof:CGray', door: 'match', shutter: 'paint:Black' },
  interior: [], flooring: 'standard', notes: '',
};

const styleOf = (id) => STYLES.find((s) => s.id === id) || STYLES.find((s) => s.id === DEFAULT_STYLE);

/** Front and back wall heights: the style's height plus any wall raise, raised for a garage door when there is one. */
export function designWalls(s) {
  const base = wallHeights(s.style, hasGarage(s.walls), s.width);
  const r = (s.wallRaise || 0) / 12;
  return { front: base.front + r, back: base.back + r };
}

export function modelConfigOf(s, highlight = null) {
  const st = styleOf(s.style), walls = designWalls(s);
  const sidingColor = colorValueOf(s.colors.siding);
  return {
    style: st.profile, width: s.width, length: s.length,
    wallFront: walls.front, wallBack: walls.back,
    dormer: s.dormer,
    siding: s.sidingMaterial === 'vinyl' && s.siding === 'panel' ? 'lap' : s.siding, trimLevel: s.trimLevel,
    windowTrim: st.windowTrimDefault !== false, porch: s.porch, roof: s.roof,
    walls: s.walls, shutters: s.shutters, vents: s.vents,
    garageDoor: { ...s.garageDoor, hex: (GARAGE_COLORS.find((c) => c.id === s.garageDoor.color) || GARAGE_COLORS[0]).hex },
    highlight,
    colors: {
      siding: sidingColor, trim: colorValueOf(s.colors.trim), roof: colorValueOf(s.colors.roof),
      door: s.colors.door !== 'match' ? colorValueOf(s.colors.door)
        : s.trimLevel === 'newengland' ? colorValueOf(s.colors.trim) : sidingColor,
      shutter: colorValueOf(s.colors.shutter),
      // fiberglass doors: white unless a door colour is picked
      fiberglass: s.colors.door === 'match' ? '#f4f4f2' : colorValueOf(s.colors.door),
    },
  };
}
