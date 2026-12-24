/** Снаряды полигона. Каждый строится из простых тел по размерам из карточки, поэтому любой размер выглядит правильно. */
import {
  BoxGeometry, BufferGeometry, CanvasTexture, Color, ConeGeometry, CylinderGeometry, DoubleSide, ExtrudeGeometry, Float32BufferAttribute, Group, LineBasicMaterial, LineSegments, Mesh, MeshStandardMaterial,
  type Object3D, RepeatWrapping, Shape, SphereGeometry, SRGBColorSpace, type Texture, TorusGeometry,
} from "three";
import { type Item, kindOf, type KindId } from "../app/course";

const textures = new Map<string, Texture>();
/** Рисунок на холсте: свои текстуры вместо чужих файлов. */
export function drawn(name: string, size: number, paint: (c: CanvasRenderingContext2D, n: number) => void): Texture {
  const known = textures.get(name);
  if (known) return known;
  const canvas = Object.assign(document.createElement("canvas"), { width: size, height: size });
  paint(canvas.getContext("2d")!, size);
  const t = new CanvasTexture(canvas);
  t.colorSpace = SRGBColorSpace;
  t.wrapS = t.wrapT = RepeatWrapping;
  t.anisotropy = 8;
  textures.set(name, t);
  return t;
}
const plywood = (): Texture => drawn("plywood", 256, (c, n) => {
  c.fillStyle = "#ffffff";
  c.fillRect(0, 0, n, n);
  for (let i = 0; i < 46; i++) {
    c.strokeStyle = `rgba(90,60,30,${0.05 + (i % 5) * 0.022})`;
    c.lineWidth = 1 + (i % 3);
    c.beginPath();
    const y = (i / 46) * n;
    c.moveTo(0, y);
    c.bezierCurveTo(n * 0.3, y + 7 * Math.sin(i), n * 0.7, y - 7 * Math.cos(i * 1.7), n, y);
    c.stroke();
  }
});

interface Kit {
  main: MeshStandardMaterial;
  wood: MeshStandardMaterial;
  dark: MeshStandardMaterial;
  steel: MeshStandardMaterial;
  white: MeshStandardMaterial;
  glow: MeshStandardMaterial;
}
function kit(color: string): Kit {
  const c = new Color(color);
  return {
    main: new MeshStandardMaterial({ color: c, roughness: 0.55 }),
    wood: new MeshStandardMaterial({ color: c, roughness: 0.75, map: plywood() }),
    dark: new MeshStandardMaterial({ color: "#20222d", roughness: 0.7 }),
    steel: new MeshStandardMaterial({ color: "#c3c8d6", roughness: 0.32, metalness: 0.75 }),
    white: new MeshStandardMaterial({ color: "#f4f5fa", roughness: 0.6 }),
    glow: new MeshStandardMaterial({ color: c, emissive: c, emissiveIntensity: 0.9, roughness: 0.5 }),
  };
}

function solid(geometry: BufferGeometry, material: MeshStandardMaterial, x = 0, y = 0, z = 0): Mesh {
  const m = new Mesh(geometry, material);
  m.position.set(x, y, z);
  m.castShadow = m.receiveShadow = true;
  return m;
}
const box = (w: number, h: number, d: number, material: MeshStandardMaterial, x = 0, y = h / 2, z = 0): Mesh => solid(rounded(w, h, d), material, x, y, z);
/** Брусок со скруглёнными рёбрами: блик на кромке делает предмет настоящим. */
function rounded(w: number, h: number, d: number): BufferGeometry {
  const r = Math.min(0.018, w / 4, h / 4, d / 4);
  if (r < 0.004) return new BoxGeometry(w, h, d);
  const s = new Shape();
  const [a, b] = [w / 2 - r, h / 2 - r];
  s.moveTo(-a, -b - r);
  s.lineTo(a, -b - r).absarc(a, -b, r, -Math.PI / 2, 0, false);
  s.lineTo(a + r, b).absarc(a, b, r, 0, Math.PI / 2, false);
  s.lineTo(-a, b + r).absarc(-a, b, r, Math.PI / 2, Math.PI, false);
  s.lineTo(-a - r, -b).absarc(-a, -b, r, Math.PI, Math.PI * 1.5, false);
  const g = new ExtrudeGeometry(s, { depth: d - 2 * r, bevelEnabled: true, bevelThickness: r, bevelSize: 0.0001, bevelSegments: 2, curveSegments: 4 });
  g.translate(0, 0, -(d - 2 * r) / 2);
  const uv = g.getAttribute("uv");
  for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) + 0.5, uv.getY(i) + 0.5);
  return g;
}
const pole = (h: number, r: number, material: MeshStandardMaterial, x: number, z: number, y = h / 2): Mesh => solid(new CylinderGeometry(r, r, h, 20), material, x, y, z);
/** Труба поперёк хода. */
function bar(length: number, r: number, material: MeshStandardMaterial, y: number, z = 0, x = 0): Mesh {
  const m = solid(new CylinderGeometry(r, r, length, 20), material, x, y, z);
  m.rotation.z = Math.PI / 2;
  return m;
}

function gate(i: Item, k: Kit, finish: boolean): Object3D[] {
  const banner = drawn(finish ? "finish" : `start${i.color}`, 512, (c, n) => {
    if (finish) {
      for (let x = 0; x < 16; x++) for (let y = 0; y < 16; y++) {
        c.fillStyle = (x + y) % 2 ? "#14151c" : "#f4f5fa";
        c.fillRect((x * n) / 16, (y * n) / 16, n / 16, n / 16);
      }
    } else {
      c.fillStyle = i.color;
      c.fillRect(0, 0, n, n);
      c.fillStyle = "#14151c";
      for (let x = 0; x < 4; x++) {
        c.beginPath();
        const a = (x * n) / 4 + n / 16;
        c.moveTo(a, n * 0.2);
        c.lineTo(a + n / 8, n * 0.5);
        c.lineTo(a, n * 0.8);
        c.lineTo(a + n / 16, n * 0.8);
        c.lineTo(a + n / 8 + n / 16, n * 0.5);
        c.lineTo(a + n / 16, n * 0.2);
        c.fill();
      }
    }
  });
  const face = new MeshStandardMaterial({ map: banner, roughness: 0.6 });
  const flag = solid(new BoxGeometry(i.w, 0.42, 0.06), face, 0, i.h - 0.21);
  const line = solid(new BoxGeometry(i.w, 0.012, i.d), k.white, 0, 0.006);
  return [box(0.12, i.h, 0.12, k.dark, -i.w / 2), box(0.12, i.h, 0.12, k.dark, i.w / 2), flag, line, box(0.4, 0.05, 0.7, k.dark, -i.w / 2), box(0.4, 0.05, 0.7, k.dark, i.w / 2)];
}

function stripes(color: string): MeshStandardMaterial {
  return new MeshStandardMaterial({ roughness: 0.5, map: drawn(`stripes${color}`, 256, (c, n) => {
    c.fillStyle = "#f4f5fa";
    c.fillRect(0, 0, n, n);
    c.fillStyle = color;
    for (let x = 0; x < 4; x++) c.fillRect((x * n) / 4, 0, n / 8, n);
  }) });
}
/** Планка с полосами поперёк. */
function plank(i: Item, w: number, h: number, d: number, y: number): Mesh {
  return solid(new BoxGeometry(w, h, d), stripes(i.color), 0, y);
}

function tireShape(outer: number, height: number): BufferGeometry {
  const g = new TorusGeometry(outer * 0.72, Math.min(outer * 0.28, height / 2), 16, 36);
  g.scale(1, 1, height / 2 / Math.min(outer * 0.28, height / 2));
  g.rotateX(Math.PI / 2);
  return g;
}

function netLines(w: number, d: number, y: number, color: string): LineSegments {
  const points: number[] = [];
  const sag = (x: number, z: number): number => y - 0.06 * Math.cos((x / w) * Math.PI) * Math.abs(Math.sin((z / 1) * Math.PI));
  const [nx, nz] = [Math.max(4, Math.round(w / 0.16)), Math.max(4, Math.round(d / 0.16))];
  const at = (a: number, b: number): [number, number, number] => {
    const [x, z] = [(a / nx - 0.5) * w, (b / nz - 0.5) * d];
    return [x, sag(x, z), z];
  };
  for (let a = 0; a <= nx; a++) for (let b = 0; b <= nz; b++) {
    if (a < nx) points.push(...at(a, b), ...at(a + 1, b));
    if (b < nz) points.push(...at(a, b), ...at(a, b + 1));
  }
  const g = new BufferGeometry();
  g.setAttribute("position", new Float32BufferAttribute(points, 3));
  return new LineSegments(g, new LineBasicMaterial({ color, transparent: true, opacity: 0.9 }));
}

const spread = (n: number, d: number): number[] => Array.from({ length: n }, (_, i) => (n === 1 ? 0 : -d / 2 + (i * d) / (n - 1)));

const BUILD: Record<KindId, (i: Item, k: Kit) => Object3D[]> = {
  start: (i, k) => gate(i, k, false),
  finish: (i, k) => gate(i, k, true),
  barrier: (i, k) => {
    const x = i.w / 2 - 0.03;
    return [
      ...[-x, x].flatMap((a) => [pole(i.h, 0.02, k.steel, a, 0), box(0.05, 0.04, Math.max(0.12, i.d), k.dark, a, 0.02, -i.d * 0.3)]),
      plank(i, i.w, Math.min(0.11, i.h * 0.4), 0.03, i.h - Math.min(0.055, i.h * 0.2)), bar(i.w - 0.06, 0.012, k.steel, i.h * 0.45),
    ];
  },
  low_bar: (i, k) => {
    const x = i.w / 2;
    return [...[-x, x].flatMap((a) => [pole(i.h + 0.3, 0.03, k.dark, a, 0), solid(new CylinderGeometry(0.18, 0.2, 0.04, 28), k.dark, a, 0.02), pole(0.07, 0.045, k.main, a, 0, i.h)]), plank(i, i.w - 0.04, 0.05, 0.05, i.h + 0.025)];
  },
  wall: (i, k) => {
    const out: Object3D[] = [box(i.w, i.h, i.d, k.wood), box(i.w + 0.06, 0.07, i.d + 0.08, k.dark, 0, i.h - 0.03)];
    // Зацепы в шахматном порядке и подпорки сзади.
    for (let r = 0; r < Math.floor((i.h - 0.3) / 0.35); r++) for (let c = 0; c < Math.floor(i.w / 0.45); c++) {
      const hold = solid(new SphereGeometry(0.055, 14, 10), (r + c) % 3 ? k.white : k.glow, (c - (Math.floor(i.w / 0.45) - 1) / 2) * 0.45 + (r % 2 ? 0.12 : -0.05), 0.35 + r * 0.35, -i.d / 2);
      hold.scale.set(1.2, 0.8, 0.75);
      out.push(hold);
    }
    for (const a of [-i.w / 2 + 0.1, i.w / 2 - 0.1]) {
      const length = Math.hypot(i.h * 0.7, 0.5);
      const brace = box(0.07, length, 0.05, k.dark, a, i.h * 0.35, i.d / 2 + 0.25);
      brace.rotation.x = -Math.atan2(0.5, i.h * 0.7);
      out.push(brace);
    }
    return out;
  },
  box: (i, k) => [box(i.w, i.h, i.d, k.wood), box(i.w - 0.04, 0.02, i.d - 0.04, k.dark, 0, i.h + 0.002), ...[-1, 1].map((s) => box(0.012, Math.min(0.06, i.h / 4), Math.min(0.2, i.d / 2), k.dark, (s * i.w) / 2, i.h * 0.65))],
  tunnel: (i, k) => {
    const [r, straightSide] = [Math.min(i.w / 2, i.h), Math.max(0, i.h - i.w / 2)];
    const g = new CylinderGeometry(1, 1, i.d, 48, 1, true, -Math.PI / 2, Math.PI);
    g.rotateX(-Math.PI / 2);
    const cloth = new MeshStandardMaterial({ color: i.color, roughness: 0.85, side: DoubleSide });
    const roof = solid(g, cloth, 0, straightSide);
    roof.scale.set(i.w / 2, r, 1);
    const out: Object3D[] = [roof];
    if (straightSide > 0.01) for (const s of [-1, 1]) out.push(solid(new BoxGeometry(0.012, straightSide, i.d), cloth, (s * i.w) / 2, straightSide / 2));
    for (const z of spread(Math.max(3, Math.round(i.d / 0.6) + 1), i.d)) {
      const hoop = solid(new TorusGeometry(1, 0.022 / (i.w / 2), 10, 40, Math.PI), k.dark, 0, straightSide, z);
      hoop.scale.set(i.w / 2 + 0.012, r + 0.012, 0.5);
      out.push(hoop);
    }
    return out;
  },
  net: (i, k) => [
    ...spread(Math.max(2, Math.round(i.d / 1) + 1), i.d).flatMap((z) => [pole(i.h, 0.025, k.dark, -i.w / 2, z), pole(i.h, 0.025, k.dark, i.w / 2, z), bar(i.w, 0.012, k.main, i.h, z)]),
    netLines(i.w, i.d, i.h, i.color),
  ],
  ladder: (i, k) => [
    ...spread(i.count + 1, i.d).map((z) => box(i.w, 0.014, 0.045, k.glow, 0, 0.007, z)),
    ...[-1, 1].map((s) => box(0.025, 0.01, i.d, k.dark, (s * i.w) / 2, 0.005)),
  ],
  tires: (i, k) => {
    const rows = Math.ceil(i.count / 2);
    const outer = Math.min(i.w / 4, i.d / rows / 1.75);
    const rubber = new MeshStandardMaterial({ color: i.color, roughness: 0.92 });
    return Array.from({ length: i.count }, (_, n) => {
      const z = rows === 1 ? 0 : -i.d / 2 + outer + (Math.floor(n / 2) + (n % 2 ? 0.45 : 0)) * ((i.d - 2 * outer) / (rows - 0.55));
      const t = solid(tireShape(outer, i.h), rubber, (n % 2 ? 1 : -1) * (i.w / 2 - outer), i.h / 2, z);
      const rim = solid(new TorusGeometry(outer * 0.72, 0.012, 8, 32), k.white, t.position.x, i.h * 0.94, z);
      rim.rotation.x = Math.PI / 2;
      return [t, rim];
    }).flat();
  },
  beam: (i, k) => {
    const r = Math.min(i.w / 2, i.h / 2);
    const log = solid(new CylinderGeometry(r, r, i.d, 28), k.wood, 0, i.h - r);
    log.rotation.x = Math.PI / 2;
    const flat = box(i.w, r, i.d, k.wood, 0, i.h - r / 2);
    const legs = [-i.d / 2 + 0.25, i.d / 2 - 0.25].flatMap((z) => [box(i.w + 0.3, 0.05, 0.12, k.dark, 0, 0.025, z), ...(i.h > 2 * r + 0.06 ? [box(0.08, i.h - 2 * r, 0.08, k.dark, 0, (i.h - 2 * r) / 2, z)] : [])]);
    return [i.w > i.h ? flat : log, ...legs, ...[-1, 1].map((s) => box(i.w * 0.9, 0.012, 0.06, k.glow, 0, i.h + 0.001, s * (i.d / 2 - 0.06)))];
  },
  ramp: (i, k) => {
    const s = new Shape();
    const [a, b] = [i.d / 2, i.d * 0.16];
    s.moveTo(-a, 0).lineTo(-b, i.h).lineTo(b, i.h).lineTo(a, 0).lineTo(-a, 0);
    const g = new ExtrudeGeometry(s, { depth: i.w, bevelEnabled: false });
    g.rotateY(-Math.PI / 2);
    g.translate(i.w / 2, 0, 0);
    const out: Object3D[] = [solid(g, k.main)];
    const slope = Math.atan2(i.h, a - b);
    for (const side of [-1, 1]) for (let n = 1; n < 7; n++) {
      const q = n / 7;
      const cleat = box(i.w * 0.94, 0.025, 0.045, k.white, 0, i.h * q + 0.008, side * (a - (a - b) * q));
      cleat.rotation.x = side * slope;
      out.push(cleat);
    }
    return out;
  },
  cones: (i, k) => spread(i.count, i.d).flatMap((z) => {
    const c = solid(new ConeGeometry(i.w * 0.36, i.h, 28, 1, true), k.main, 0, i.h / 2 + 0.015, z);
    const ring = solid(new CylinderGeometry(i.w * 0.36 * 0.42, i.w * 0.36 * 0.62, i.h * 0.2, 28, 1, true), k.white, 0, i.h * 0.48 + 0.015, z);
    ring.scale.set(1.04, 1, 1.04);
    return [c, ring, box(i.w, 0.025, i.w, k.main, 0, 0.0125, z)];
  }),
  dumbbells: (i, k) => {
    const out: Object3D[] = [];
    for (const s of [-1, 1]) out.push(box(0.05, i.h, 0.06, k.dark, (s * i.w) / 2, i.h / 2, i.d / 2 - 0.05), box(0.06, 0.05, i.d, k.dark, (s * i.w) / 2, 0.025));
    const shelves = i.count > 3 ? [i.h, i.h * 0.52] : [i.h];
    shelves.forEach((y, row) => {
      const shelf = box(i.w, 0.03, i.d * 0.7, k.dark, 0, y - 0.05);
      out.push(shelf);
      const here = row ? i.count - Math.ceil(i.count / 2) : i.count > 3 ? Math.ceil(i.count / 2) : i.count;
      for (let n = 0; n < here; n++) {
        const size = 0.055 + 0.009 * n + 0.012 * row;
        const x = ((n + 0.5) / here - 0.5) * (i.w - 0.1);
        for (const dx of [-0.075, 0.075]) {
          const grip = solid(new CylinderGeometry(0.014, 0.014, i.d * 0.55, 12), k.steel, x + dx * (i.w / 1.4) * Math.min(1, 3 / here), y + size - 0.035);
          grip.rotation.x = Math.PI / 2;
          out.push(grip);
          for (const z of [-1, 1]) {
            const head = solid(new CylinderGeometry(size, size, i.d * 0.2, 8), k.main, grip.position.x, grip.position.y, z * i.d * 0.23);
            head.rotation.x = Math.PI / 2;
            out.push(head);
          }
        }
      }
    });
    return out;
  },
  mat: (i, k) => {
    const mat = box(i.w, 0.022, i.d, k.main, 0, 0.011);
    return [mat, ...[-1, 1].map((s) => box(i.w * 0.86, 0.004, 0.03, k.white, 0, 0.0225, s * (i.d / 2 - 0.12)))];
  },
  rings: (i, k) => {
    const x = i.w / 2;
    const y = Math.min(i.h - 0.4, 2.15);
    return [
      ...[-x, x].flatMap((a) => [box(0.09, i.h, 0.09, k.main, a), box(0.1, 0.06, 1, k.dark, a, 0.03)]), box(i.w + 0.09, 0.09, 0.09, k.main, 0, i.h),
      ...[-0.27, 0.27].flatMap((a) => {
        const ring = solid(new TorusGeometry(0.115, 0.016, 12, 36), k.wood, a, y);
        return [ring, box(0.03, i.h - y - 0.11, 0.004, k.dark, a, (i.h + y + 0.11) / 2)];
      }),
    ];
  },
  platform: (i, k) => {
    const disc = solid(new CylinderGeometry(0.5, 0.5, i.h, 64), k.dark, 0, i.h / 2);
    const rim = solid(new TorusGeometry(0.485, 0.012, 10, 72), k.glow, 0, i.h);
    rim.rotation.x = Math.PI / 2;
    disc.scale.set(i.w, 1, i.d);
    rim.scale.set(i.w, i.d, 1);
    return [disc, rim];
  },
};

export function buildItem(i: Item): Group {
  const g = new Group();
  g.name = i.id;
  g.add(...BUILD[i.kind](i, kit(i.color || kindOf(i.kind).color)));
  g.position.set(i.x, 0, i.z);
  g.rotation.y = (i.turn * Math.PI) / 180;
  return g;
}

/** Освобождает память видеокарты. Общие рисунки остаются. */
export function drop(root: Object3D): void {
  root.traverse((o) => {
    if (o instanceof Mesh || o instanceof LineSegments) {
      o.geometry.dispose();
      for (const m of [o.material].flat()) m.dispose();
    }
  });
  root.removeFromParent();
}
