import { useEffect, useImperativeHandle, useRef } from 'react'
import { heightField } from './field'
import type { Calm, Sounding } from './soundings'
import { useThemeStore } from '@/stores/themeStore'

const VERTEX = `#version 300 es
in vec2 corner;
out vec2 uv;
void main() {
  uv = vec2(corner.x, -corner.y) * 0.5 + 0.5;
  gl_Position = vec4(corner, 0.0, 1.0);
}`

const FRAGMENT = `#version 300 es
precision highp float;
uniform sampler2D field;
uniform vec2 size;
uniform float tide;
uniform vec3 wave;
uniform vec3 camera;
uniform float fade;
uniform vec3 tint[7];
in vec2 uv;
out vec4 color;

vec4 cubic(float v) {
  vec4 n = vec4(1.0, 2.0, 3.0, 4.0) - v;
  vec4 s = n * n * n;
  float x = s.x;
  float y = s.y - 4.0 * s.x;
  float z = s.z - 4.0 * s.y + 6.0 * s.x;
  return vec4(x, y, z, 6.0 - x - y - z) / 6.0;
}

// 双三次采样。低分辨率的高度场直接双线性放大，等深线会有折角
float heightAt(vec2 p) {
  vec2 res = vec2(textureSize(field, 0));
  p = p * res - 0.5;
  vec2 f = fract(p);
  p -= f;
  vec4 xc = cubic(f.x);
  vec4 yc = cubic(f.y);
  vec4 c = p.xxyy + vec2(-0.5, 1.5).xyxy;
  vec4 s = vec4(xc.xz + xc.yw, yc.xz + yc.yw);
  vec4 o = (c + vec4(xc.yw, yc.yw) / s) / res.xxyy;
  float sx = s.x / (s.x + s.y);
  float sy = s.z / (s.z + s.w);
  return mix(
    mix(texture(field, o.yw).r, texture(field, o.xw).r, sx),
    mix(texture(field, o.yz).r, texture(field, o.xz).r, sx),
    sy
  );
}

float line(float value, float width) {
  float slope = max(fwidth(value), 1e-5);
  return 1.0 - smoothstep(width - 0.5, width + 0.6, abs(value) / slope);
}

void main() {
  // 平移和缩放在这里换算，等深线在任何倍率下都是清晰的细线
  vec2 at = (uv * size - camera.xy) / (camera.z * size);
  vec2 inner = min(at, 1.0 - at);
  float open = mix(1.0, smoothstep(0.0, 0.14, min(inner.x, inner.y)), fade);
  float h = heightAt(clamp(at, 0.0, 1.0)) * open + tide;
  float away = distance(uv * size, wave.xy * size) - wave.z * 460.0;
  h += sin(away * 0.085) * exp(-away * away / 5200.0) * exp(-wave.z * 1.5) * 0.17 * step(0.0, wave.z);

  float edge = max(fwidth(h) * 1.2, 0.002);
  vec3 c = tint[0];
  c = mix(c, tint[1], smoothstep(0.13 - edge, 0.13 + edge, h));
  c = mix(c, tint[2], smoothstep(0.29 - edge, 0.29 + edge, h));
  c = mix(c, tint[3], smoothstep(0.45 - edge, 0.45 + edge, h));
  c = mix(c, tint[4], smoothstep(0.69 - edge, 0.69 + edge, h));

  // 等深线间隔 0.08。平坦处斜率接近零，不画，否则会糊成一片
  float steps = h / 0.08;
  float slope = fwidth(steps);
  float ring = line(fract(steps - 0.5) - 0.5, 0.45);
  float visible = smoothstep(0.004, 0.02, slope) * smoothstep(0.03, 0.12, h) * (1.0 - step(0.69, h));
  c = mix(c, tint[5], ring * visible * 0.75);
  c = mix(c, tint[6], line(h - 0.69, 0.9));
  color = vec4(c, 1.0);
}`

const TINTS = [
  '--chart-deep',
  '--chart-1',
  '--chart-2',
  '--chart-3',
  '--chart-land',
  '--chart-line',
  '--chart-coast',
]

function rgb(hex: string): number[] {
  const n = parseInt(hex.trim().slice(1), 16)
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255]
}

function build(gl: WebGL2RenderingContext) {
  const program = gl.createProgram()
  for (const [type, source] of [
    [gl.VERTEX_SHADER, VERTEX],
    [gl.FRAGMENT_SHADER, FRAGMENT],
  ] as const) {
    const shader = gl.createShader(type)
    if (!shader) return null
    gl.shaderSource(shader, source)
    gl.compileShader(shader)
    gl.attachShader(program, shader)
  }
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null
  gl.useProgram(program)
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)
  const corner = gl.getAttribLocation(program, 'corner')
  gl.enableVertexAttribArray(corner)
  gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0)
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture())
  for (const [name, value] of [
    [gl.TEXTURE_MIN_FILTER, gl.LINEAR],
    [gl.TEXTURE_MAG_FILTER, gl.LINEAR],
    [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE],
    [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE],
  ] as const) {
    gl.texParameteri(gl.TEXTURE_2D, name, value)
  }
  const at = (name: string) => gl.getUniformLocation(program, name)
  return {
    size: at('size'),
    tide: at('tide'),
    wave: at('wave'),
    camera: at('camera'),
    fade: at('fade'),
    tint: at('tint'),
    dispose: () => gl.deleteProgram(program),
  }
}

export interface Camera {
  x: number
  y: number
  /** 放大倍率 */
  k: number
}

export interface SeaChartHandle {
  /** 从某一点荡开一圈波纹，坐标为画布宽高的比例 */
  ripple: (x: number, y: number) => void
}

interface Scene {
  show: (points: Sounding[], calm?: Calm) => void
  look: (camera?: Camera) => void
  ripple: (x: number, y: number) => void
  stop: () => void
}

const ROWS = 112
const MORPH = 700

function createScene(el: HTMLCanvasElement): Scene | null {
  const gl = el.getContext?.('webgl2', { antialias: false, alpha: false })
  const uniforms = gl && build(gl)
  if (!gl || !uniforms) return null

  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const styles = getComputedStyle(document.documentElement)
  gl.uniform3fv(uniforms.tint, TINTS.flatMap((name) => rgb(styles.getPropertyValue(name))))

  let points: Sounding[] | null = null
  let calm: Calm | undefined
  let camera: Camera | undefined
  let wave: { x: number; y: number; start: number } | null = null
  let cols = 0
  let field: Float32Array | null = null
  let morph: { from: Float32Array; to: Float32Array; start: number } | null = null
  let frame = 0
  let last = 0
  let visible = true

  const upload = (data: Float32Array) => {
    field = data
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R16F, cols, ROWS, 0, gl.RED, gl.FLOAT, data)
  }
  const draw = (now: number) => {
    if (morph) {
      const { from, to, start } = morph
      const t = Math.min(1, (now - start) / MORPH)
      const eased = 1 - (1 - t) ** 3
      upload(t < 1 ? from.map((v, i) => v + (to[i]! - v) * eased) : to)
      if (t === 1) morph = null
    }
    const age = wave ? (now - wave.start) / 1000 : -1
    if (age > 2.6) wave = null
    gl.uniform2f(uniforms.size, el.clientWidth, el.clientHeight)
    gl.uniform1f(uniforms.tide, still ? 0 : Math.sin(now / 2600) * 0.013)
    gl.uniform3f(uniforms.wave, wave?.x ?? 0, wave?.y ?? 0, age)
    gl.uniform3f(uniforms.camera, camera?.x ?? 0, camera?.y ?? 0, camera?.k ?? 1)
    gl.uniform1f(uniforms.fade, camera ? 1 : 0)
    gl.drawArrays(gl.TRIANGLES, 0, 3)
  }
  const loop = (now: number) => {
    frame = 0
    const busy = Boolean(wave || morph)
    // 潮汐每秒 20 帧足够；有波纹或正在变形时用满帧率
    if (busy || now - last > 48) {
      last = now
      draw(now)
    }
    if (visible && !document.hidden && (!still || busy)) schedule()
  }
  const schedule = () => {
    if (!frame) frame = requestAnimationFrame(loop)
  }

  const resize = () => {
    const { clientWidth: w, clientHeight: h } = el
    if (!w || !h) return
    const ratio = Math.min(window.devicePixelRatio || 1, 2)
    el.width = Math.round(w * ratio)
    el.height = Math.round(h * ratio)
    gl.viewport(0, 0, el.width, el.height)
    cols = Math.min(400, Math.round((ROWS * w) / h))
    morph = null
    if (points) upload(heightField(points, cols, ROWS, w / h, calm))
    draw(performance.now())
    schedule()
  }

  const sizes = new ResizeObserver(resize)
  sizes.observe(el)
  const views = new IntersectionObserver(([entry]) => {
    visible = Boolean(entry?.isIntersecting)
    if (visible) schedule()
  })
  views.observe(el)
  document.addEventListener('visibilitychange', schedule)

  return {
    show: (next, nextCalm) => {
      points = next
      calm = nextCalm
      if (!cols) return
      const to = heightField(next, cols, ROWS, el.clientWidth / el.clientHeight, calm)
      if (field && !still && !document.hidden) {
        morph = { from: field, to, start: performance.now() }
        schedule()
      } else {
        // 页面在后台时动画会停住，直接到位
        morph = null
        upload(to)
        draw(performance.now())
      }
    },
    look: (next) => {
      camera = next
      if (cols) draw(performance.now())
    },
    ripple: (x, y) => {
      if (still) return
      wave = { x, y, start: performance.now() }
      schedule()
    },
    stop: () => {
      cancelAnimationFrame(frame)
      sizes.disconnect()
      views.disconnect()
      document.removeEventListener('visibilitychange', schedule)
      uniforms.dispose()
    },
  }
}

/**
 * 用等深线表现一组点的疏密。潮汐缓慢起伏，波纹经过时等深线随之弯曲，换一组点时海底平滑变形。
 * 纯装饰，浏览器不支持 WebGL2 时留空，不影响使用。
 */
export function SeaChart({
  points,
  calm,
  camera,
  className,
  ref,
}: {
  points: Sounding[]
  calm?: Calm
  /** 跟随前景平移和缩放。传入后四周会淡入深水 */
  camera?: Camera
  className?: string
  ref?: React.Ref<SeaChartHandle>
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const scene = useRef<Scene | null>(null)
  const dark = useThemeStore((s) => s.dark)

  useImperativeHandle(ref, () => ({
    ripple: (x, y) => scene.current?.ripple(x, y),
  }))

  useEffect(() => {
    scene.current = canvas.current && createScene(canvas.current)
    return () => {
      scene.current?.stop()
      scene.current = null
    }
  }, [dark])

  useEffect(() => scene.current?.show(points, calm), [points, calm, dark])
  useEffect(() => scene.current?.look(camera), [camera, dark])

  return <canvas ref={canvas} className={className} aria-hidden="true" />
}
