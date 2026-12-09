// Schematic geometry for a facility hierarchy. Footprints are equal unless an administrator saved a placement,
// so nothing on screen implies a physical size that nobody has supplied.
const SIZE = 10
const GAP = 3
const SLAB = 0.4
const FLOOR_H = 1.4
const FLOOR_GAP = 0.5
const TILE_H = 1
export const MAX_BOXES = 300

export const isFloor = zone => zone.kind === 'floor'

/** Basement below ground, ground, then numbered floors; anything unnumbered keeps its name order at the top. */
export function sortFloors(floors) {
  const rank = ({ name }) => {
    const number = Number(/-?\d+/.exec(name)?.[0] ?? NaN)
    if (/basement|^b\d/i.test(name)) return -(Math.abs(number) || 1)
    if (/ground|^g\b/i.test(name)) return 0
    return Number.isNaN(number) ? Number.MAX_SAFE_INTEGER : number
  }
  return [...floors].sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name, undefined, { numeric: true }))
}

function grid(count, x, y, width, depth, gap) {
  const columns = Math.ceil(Math.sqrt(count))
  const rows = Math.ceil(count / columns)
  const w = (width - gap * (columns - 1)) / columns
  const d = (depth - gap * (rows - 1)) / rows
  return Array.from({ length: count }, (_, i) => ({ x: x + (i % columns) * (w + gap), y: y + Math.floor(i / columns) * (d + gap), w, d }))
}

/** A saved placement is relative to the parent's corner and wins over the generated one. */
const placed = (zone, origin, generated) => (zone.layout
  ? { x: origin.x + zone.layout.x, y: origin.y + zone.layout.y, w: zone.layout.width, d: zone.layout.depth, h: zone.layout.height }
  : generated)

function item(zone, rect, z, levels) {
  const children = zone.children || []
  const expand = levels > 0 && children.length > 0
  const height = expand ? SLAB : isFloor(zone) ? FLOOR_H : TILE_H
  const box = { x: rect.x, y: rect.y, w: rect.w, d: rect.d, z, h: rect.h ?? height }
  if (!expand) return { zone, box, children: [] }
  const floors = sortFloors(children.filter(isFloor))
  const rest = children.filter(c => !isFloor(c))
  const top = z + box.h
  const inset = Math.min(box.w, box.d) * 0.06
  const inner = { x: box.x + inset, y: box.y + inset, w: box.w - inset * 2, d: box.d - inset * 2 }
  const stackWidth = floors.length && rest.length ? inner.w * 0.68 : inner.w
  const stack = floors.map((floor, i) => {
    const rect2 = placed(floor, box, { x: inner.x, y: inner.y, w: stackWidth, d: inner.d, h: undefined })
    // Rooms of a stacked floor would be hidden by the floor above: they appear when that floor is opened on its own.
    return item(floor, rect2, top + i * (FLOOR_H + FLOOR_GAP), floors.length === 1 ? levels - 1 : 0)
  })
  const area = floors.length ? { x: inner.x + stackWidth + inset, y: inner.y, w: inner.w - stackWidth - inset, d: inner.d } : inner
  const cells = rest.length ? grid(rest.length, area.x, area.y, area.w, area.d, inset) : []
  const tiles = rest.map((child, i) => item(child, placed(child, box, cells[i]), top, levels - 1))
  return { zone, box, children: [...stack, ...tiles] }
}

export const flatten = items => items.flatMap(i => [i, ...flatten(i.children)])

/**
 * Boxes for the whole site (focus null: zones and their direct children) or for one opened zone (two levels below it).
 * Large facilities are drawn one level shallower, and past MAX_BOXES the remainder is left to the list view.
 */
export function buildScene(zones, focus = null) {
  const roots = focus ? [focus] : zones || []
  const shown = roots.slice(0, MAX_BOXES)
  const build = levels => {
    if (focus) return [item(focus, { x: 0, y: 0, w: SIZE * 2, d: SIZE * 2 }, 0, levels + 1)]
    const columns = Math.ceil(Math.sqrt(shown.length || 1))
    return shown.map((zone, i) => {
      const cell = { x: (i % columns) * (SIZE + GAP), y: Math.floor(i / columns) * (SIZE + GAP), w: SIZE, d: SIZE }
      return item(zone, placed(zone, { x: 0, y: 0 }, cell), 0, levels)
    })
  }
  let items = build(1)
  let shallow = false
  if (flatten(items).length > MAX_BOXES) { items = build(0); shallow = true }
  let omitted = roots.length - shown.length
  if (focus && flatten(items).length > MAX_BOXES) {
    const kept = items[0].children.slice(0, MAX_BOXES - 1)
    omitted = items[0].children.length - kept.length
    items = [{ ...items[0], children: kept }]
  }
  return { items, omitted, shallow }
}

const radians = degrees => degrees * Math.PI / 180

/** Orthographic camera. Returns [screen x, screen y, depth]; a larger depth is nearer to the viewer. */
export function project([x, y, z], { yaw, pitch }) {
  const a = radians(yaw)
  const p = radians(pitch)
  const xr = x * Math.cos(a) - y * Math.sin(a)
  const yr = x * Math.sin(a) + y * Math.cos(a)
  return [xr, yr * Math.sin(p) - z * Math.cos(p), yr * Math.cos(p) + z * Math.sin(p)]
}

const corners = ({ x, y, z, w, d, h }) => [x, x + w].flatMap(cx => [y, y + d].flatMap(cy => [z, z + h].map(cz => [cx, cy, cz])))

/** The faces of a box the camera can see, sides first and the top last. */
export function visibleFaces({ x, y, z, w, d, h }, camera) {
  const a = radians(camera.yaw)
  const top = z + h
  const sides = [
    { side: 'north', normal: [0, -1], points: [[x, y, z], [x + w, y, z], [x + w, y, top], [x, y, top]] },
    { side: 'south', normal: [0, 1], points: [[x, y + d, z], [x + w, y + d, z], [x + w, y + d, top], [x, y + d, top]] },
    { side: 'west', normal: [-1, 0], points: [[x, y, z], [x, y + d, z], [x, y + d, top], [x, y, top]] },
    { side: 'east', normal: [1, 0], points: [[x + w, y, z], [x + w, y + d, z], [x + w, y + d, top], [x + w, y, top]] },
  ].filter(f => f.normal[0] * Math.sin(a) + f.normal[1] * Math.cos(a) > 1e-6)
  return [...sides, { side: 'top', points: [[x, y, top], [x + w, y, top], [x + w, y + d, top], [x, y + d, top]] }]
    .map(f => ({ side: f.side, points: f.points.map(point => project(point, camera)) }))
}

/** Painter's order for siblings: farther footprints first, and lower before higher when footprints coincide. */
export function paintOrder(items, camera) {
  const away = ({ box }) => Math.round(project([box.x + box.w / 2, box.y + box.d / 2, 0], { ...camera, pitch: 0 })[2] * 100)
  return [...items].sort((a, b) => away(a) - away(b) || a.box.z - b.box.z)
}

/** Centre and radius of everything drawn, so rotating never changes the zoom. */
export function bounds(items) {
  const points = flatten(items).flatMap(i => corners(i.box))
  if (!points.length) return { centre: [0, 0, 0], radius: SIZE }
  const centre = [0, 1, 2].map(axis => (Math.min(...points.map(p => p[axis])) + Math.max(...points.map(p => p[axis]))) / 2)
  return { centre, radius: Math.max(...points.map(p => Math.hypot(...p.map((v, axis) => v - centre[axis])))) || SIZE }
}
