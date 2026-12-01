// Catalogue of choices shown in the side panel.
// profile: roof shape used by the 3D model; family: painted (panel siding) or vinyl (lap siding).

const std = (id, name, profile, family, extra = {}) => ({ id, name, profile, family, ...extra });

// pitch: roof rise per 12 in. of run. dormers: dormer types this style can take.
export const CATEGORIES = [
  {
    id: 'lantz', name: 'Lantz Series', styles: [
      std('classic', 'Classic', 'gable', 'painted', { pitch: 9, dormers: ['country'] }),
      std('cape-cod', 'Cape Cod', 'gable', 'painted', { pitch: 6.5 }),
      std('a-frame', 'A-Frame', 'gable', 'painted', { pitch: 5 }),
    ],
  },
];

export const DORMERS = [
  { id: 'country', name: 'Country Dormer', defaultWindows: 3 },
];

export const SIDING = [
  { id: 'panel', name: 'Smooth Panel', swatch: 'repeating-linear-gradient(90deg,#8a909a 0 9px,#737984 9px 10px)' },
  { id: 'lap', name: 'Lap Siding', swatch: 'repeating-linear-gradient(180deg,#e6e0d2 0 9px,#c9c1ae 9px 10px)' },
];

export const TRIM = [
  { id: 'aluminum', name: 'Aluminum Corners' },
  { id: 'wood', name: 'Standard Wood Corners' },
  { id: 'ne', name: 'NE Wood Corners' },
];

export const PORCH = [
  { id: false, name: 'No Porch' },
  { id: true, name: 'Front Porch (Composite)' },
];

export const HEIGHTS = [
  { id: 5.75, name: `5'9"` },
  { id: 6 + 1 / 3, name: `6'4"` },
  { id: 6.5, name: `6'6"` },
  { id: 7, name: `7'` },
  { id: 7.5, name: `7'6"` },
  { id: 8, name: `8'` },
];

export const ROOFS = [
  { id: 'shingles', name: 'Architectural Shingles', swatch: 'repeating-linear-gradient(180deg,#3d4148 0 7px,#2a2d32 7px 8px)' },
  { id: 'metal', name: 'Metal', swatch: 'repeating-linear-gradient(90deg,#5b6068 0 10px,#454950 10px 12px)' },
  { id: 'seam', name: 'Standing Seam Metal', swatch: 'repeating-linear-gradient(90deg,#4d525a 0 15px,#7a7f86 15px 16px)' },
  { id: 'translucent', name: 'Translucent Roof', swatch: 'linear-gradient(135deg,#eef3f5,#cfd9de)' },
  { id: 'shake', name: 'Cedar Shake', swatch: 'repeating-linear-gradient(180deg,#a17b58 0 8px,#7d5c40 8px 9px)' },
];

export const FRAMES = [
  { id: '2x4', name: '2x4 Wall Framing' },
  { id: '2x6', name: '2x6 Wall Framing' },
];

// Nominal widths are 6, 8, 10, 12 and 14 ft. TODO: confirm which lengths each width comes in.
export const SIZES = {
  normal: [[8, 10], [8, 12], [10, 12], [10, 14], [10, 16], [10, 20], [12, 16], [12, 20], [12, 24], [14, 20]],
  wide: [[14, 20], [16, 20], [16, 24], [20, 20], [20, 24], [24, 24]],
};

// Built (frame) widths in inches from the Lantz skid layout sheet. TODO: 14 wide is not on that sheet yet.
const FRAME_WIDTH_IN = { 6: 71, 8: 92, 10: 117.5, 12: 138 };
export const actualWidth = (nominal) => (FRAME_WIDTH_IN[nominal] ?? nominal * 12 - 6) / 12;

// Default sidewall height: 6'4", except the 12 wide Classic at 5'9".
export const defaultWallHeight = (styleId, width) => (styleId === 'classic' && width === 12 ? 5.75 : 6 + 1 / 3);

export const COLORS = {
  siding: [
    ['Slate Gray', '#737985'], ['Barn Red', '#8b2f2a'], ['Hunter Green', '#355b3e'], ['Navy', '#2f3d55'],
    ['Charcoal', '#43474f'], ['Clay', '#cdbf9f'], ['Tan', '#b49d78'], ['Sky Blue', '#8ea9bf'], ['White', '#f0f0ee'],
  ],
  trim: [['Light Gray', '#c6cad0'], ['White', '#f4f4f2'], ['Black', '#26292e'], ['Clay', '#cdbf9f']],
  roof: [['Charcoal', '#34373d'], ['Black', '#1f2124'], ['Weathered Wood', '#5d4c3d'], ['Forest Green', '#2f4a3a'], ['Colonial Red', '#7a2b26'], ['Pewter', '#6c7077']],
  door: [['Match Siding', 'match'], ['White', '#f4f4f2'], ['Black', '#26292e'], ['Barn Red', '#8b2f2a']],
  shutter: [['Black', '#1d2025'], ['White', '#f4f4f2'], ['Barn Red', '#8b2f2a'], ['Hunter Green', '#355b3e']],
};

export const DOORS = [
  { id: 'double', name: 'Double Door' },
  { id: 'single', name: 'Single Door' },
];

export const INTERIOR = [
  { id: 'loft', name: 'Storage Loft' },
  { id: 'shelves', name: 'Shelving Package' },
  { id: 'workbench', name: 'Workbench' },
  { id: 'electric', name: 'Electrical Package' },
];

export const FLOORING = [
  { id: 'standard', name: 'Standard Plywood' },
  { id: 'treated', name: 'Pressure-Treated Plywood' },
  { id: 'diamond', name: 'Diamond Plate Overlay' },
];
