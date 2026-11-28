// Catalogue of choices shown in the side panel.
// profile: roof shape used by the 3D model; family: painted (panel siding) or vinyl (lap siding).

const std = (id, name, profile, family, extra = {}) => ({ id, name, profile, family, ...extra });

export const CATEGORIES = [
  {
    id: 'standard', name: 'Standard Series', styles: [
      std('painted-a-frame', 'Painted A-Frame', 'gable', 'painted'),
      std('vinyl-a-frame', 'Vinyl A-Frame', 'gable', 'vinyl'),
      std('painted-dutch', 'Painted Dutch', 'gambrel', 'painted'),
      std('vinyl-dutch', 'Vinyl Dutch', 'gambrel', 'vinyl'),
      std('painted-mini-barn', 'Painted Mini Barn', 'barn', 'painted'),
      std('vinyl-mini-barn', 'Vinyl Mini Barn', 'barn', 'vinyl'),
      std('painted-cape', 'Painted Cape', 'cape', 'painted'),
      std('vinyl-cape', 'Vinyl Cape', 'cape', 'vinyl'),
      std('painted-quaker', 'Painted Quaker', 'quaker', 'painted'),
      std('vinyl-quaker', 'Vinyl Quaker', 'quaker', 'vinyl'),
      std('painted-lean-to', 'Painted Lean-to', 'lean', 'painted'),
      std('vinyl-lean-to', 'Vinyl Lean-to', 'lean', 'vinyl'),
      std('painted-a-frame-garage', 'Painted A-Frame Garage', 'gable', 'painted', { garage: true }),
      std('vinyl-a-frame-garage', 'Vinyl A-Frame Garage', 'gable', 'vinyl', { garage: true }),
      std('painted-dutch-garage', 'Painted Dutch Garage', 'gambrel', 'painted', { garage: true }),
      std('vinyl-dutch-garage', 'Vinyl Dutch Garage', 'gambrel', 'vinyl', { garage: true }),
      std('painted-cape-garage', 'Painted Cape Garage', 'cape', 'painted', { garage: true }),
      std('vinyl-cape-garage', 'Vinyl Cape Garage', 'cape', 'vinyl', { garage: true }),
      std('painted-5-pitch-double-wide', 'Painted 5 Pitch Double Wide', 'low', 'painted', { wide: true }),
      std('vinyl-5-pitch-double-wide', 'Vinyl 5 Pitch Double Wide', 'low', 'vinyl', { wide: true }),
      std('painted-3-pitch-double-wide', 'Painted 3 Pitch Double Wide', 'low', 'painted', { wide: true, flat: true }),
      std('vinyl-3-pitch-double-wide', 'Vinyl 3 Pitch Double Wide', 'low', 'vinyl', { wide: true, flat: true }),
    ],
  },
  { id: 'budget', name: 'Budget Series', styles: [std('utility-a-frame', 'Utility A-Frame', 'gable', 'painted'), std('utility-lean-to', 'Utility Lean-to', 'lean', 'painted'), std('utility-barn', 'Utility Barn', 'gambrel', 'painted')] },
  { id: 'new-england', name: 'New England Series', styles: [std('ne-colonial', 'Colonial', 'cape', 'painted'), std('ne-saltbox', 'Saltbox', 'quaker', 'painted'), std('ne-gambrel', 'Gambrel', 'gambrel', 'vinyl')] },
  { id: 'farmhouse', name: 'Farmhouse Series', styles: [std('farmhouse', 'Farmhouse', 'cape', 'painted'), std('farmhouse-garage', 'Farmhouse Garage', 'cape', 'painted', { garage: true })] },
  { id: 'garages', name: 'Prefab Garages', styles: [std('garage-1', 'One-Car Garage', 'gable', 'painted', { garage: true }), std('garage-2', 'Two-Car Garage', 'low', 'vinyl', { garage: true, wide: true })] },
  { id: 'greenhouses', name: 'Greenhouses', styles: [std('greenhouse', 'Gable Greenhouse', 'gable', 'painted', { greenhouse: true })] },
  { id: 'pool-bars', name: 'Pool Bars', styles: [std('pool-bar', 'Cabana Bar', 'lean', 'vinyl')] },
  { id: 'saunas', name: 'Saunas', styles: [std('sauna', 'Sauna Cabin', 'gable', 'painted')] },
  { id: 'horse-barns', name: 'Horse Barns', styles: [std('run-in', 'Run-In Shed', 'lean', 'painted'), std('horse-barn', 'Horse Barn', 'gambrel', 'painted')] },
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

export const SIZES = {
  normal: [[8, 10], [8, 12], [10, 12], [10, 14], [10, 16], [10, 20], [12, 16], [12, 20], [12, 24]],
  wide: [[14, 20], [16, 20], [16, 24], [20, 20], [20, 24], [24, 24]],
};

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
