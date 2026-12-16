/** WebGL2 compositor: draws a scene's layers over black, each quad textured from its
 * item's <video>/<img>, with the look applied as the renderer's filters do it —
 * ffmpeg `eq` (brightness/contrast on luma, saturation on chroma) then
 * `colortemperature` (Tanner Helland's kelvin→RGB multiplier). */

import type { Layer } from "./scene";

const VERTEX = `#version 300 es
in vec2 a_pos;
uniform vec2 u_out;
uniform vec4 u_pane;   // cx, cy, width, height (output px)
uniform float u_rot;   // radians, clockwise
uniform vec4 u_dst;    // quad inside the pane, fractions
uniform vec4 u_uv;
out vec2 v_uv;
out vec2 v_out;
void main() {
  vec2 inPane = mix(u_dst.xy, u_dst.zw, a_pos);
  vec2 local = (inPane - 0.5) * u_pane.zw;
  float c = cos(u_rot), s = sin(u_rot);
  vec2 p = u_pane.xy + vec2(local.x * c - local.y * s, local.x * s + local.y * c);
  v_out = p;
  v_uv = mix(u_uv.xy, u_uv.zw, a_pos);
  gl_Position = vec4(p.x / u_out.x * 2.0 - 1.0, 1.0 - p.y / u_out.y * 2.0, 0.0, 1.0);
}`;

const FRAGMENT = `#version 300 es
precision highp float;
in vec2 v_uv;
in vec2 v_out;
uniform sampler2D u_tex;
uniform vec2 u_out;
uniform float u_opacity;
uniform int u_grade;       // 0 none, 1 eq, 2 eq + temperature, 3 temperature
uniform vec3 u_eq;         // brightness, contrast, saturation
uniform vec3 u_temp;       // RGB multiplier
uniform int u_mask;        // 0 none, 1 wipe-left, 2 wipe-right, 3 dissolve
uniform float u_progress;
out vec4 color;

float rand(vec2 co) { return fract(sin(dot(co, vec2(12.9898, 78.233))) * 43758.5453); }

void main() {
  vec4 c = texture(u_tex, v_uv);
  vec3 rgb = c.rgb;
  if (u_grade == 1 || u_grade == 2) {
    float y = dot(rgb, vec3(0.299, 0.587, 0.114));
    float cb = (rgb.b - y) * 0.564;
    float cr = (rgb.r - y) * 0.713;
    y = clamp((y - 0.5) * u_eq.y + 0.5 + u_eq.x, 0.0, 1.0);
    cb *= u_eq.z;
    cr *= u_eq.z;
    rgb = vec3(y + 1.403 * cr, y - 0.344 * cb - 0.714 * cr, y + 1.773 * cb);
  }
  if (u_grade >= 2) rgb *= u_temp;
  float alpha = c.a * u_opacity;
  if (u_mask == 1 && v_out.x <= u_out.x * (1.0 - u_progress)) discard;
  if (u_mask == 2 && v_out.x > u_out.x * u_progress) discard;
  if (u_mask == 3 && rand(floor(v_out)) * 2.0 + (1.0 - u_progress) * 2.0 - 1.5 >= 0.5) discard;
  color = vec4(clamp(rgb, 0.0, 1.0) * alpha, alpha);
}`;

export type Drawable = HTMLVideoElement | HTMLImageElement;

/** ffmpeg colortemperature's kelvin2rgb. */
export function kelvinToRgb(kelvin: number): [number, number, number] {
  const k = kelvin / 100;
  let r: number;
  let g: number;
  if (k <= 66) {
    r = 1;
    g = 0.39008157876901960784 * Math.log(k) - 0.63184144378862745098;
  } else {
    const t = Math.max(k - 60, 0);
    r = 1.29293618606274509804 * Math.pow(t, -0.1332047592);
    g = 1.12989086089529411765 * Math.pow(t, -0.0755148492);
  }
  let b: number;
  if (k >= 66) b = 1;
  else if (k <= 19) b = 0;
  else b = 0.54320678911019607843 * Math.log(k - 10) - 1.19625408914;
  const clamp = (v: number) => Math.min(Math.max(v, 0), 1);
  return [clamp(r), clamp(g), clamp(b)];
}

export class Compositor {
  private gl: WebGL2RenderingContext;
  private program: WebGLProgram;
  private uniforms: Record<string, WebGLUniformLocation | null> = {};
  private textures = new WeakMap<Drawable, WebGLTexture>();
  private uploaded = new WeakMap<Drawable, number>();
  private created: WebGLTexture[] = [];
  private buffer: WebGLBuffer | null = null;

  constructor(private canvas: HTMLCanvasElement) {
    const gl = canvas.getContext("webgl2", { premultipliedAlpha: true, antialias: true, alpha: false });
    if (!gl) throw new Error("This browser can't draw the preview (WebGL2 is off)");
    this.gl = gl;
    this.program = link(gl, VERTEX, FRAGMENT);
    gl.useProgram(this.program);
    for (const name of ["u_out", "u_pane", "u_rot", "u_dst", "u_uv", "u_tex", "u_opacity", "u_grade", "u_eq", "u_temp", "u_mask", "u_progress"]) {
      this.uniforms[name] = gl.getUniformLocation(this.program, name);
    }
    const buffer = gl.createBuffer();
    this.buffer = buffer;
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(this.program, "a_pos");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
  }

  /** Draw `layers` for an output of `width`×`height` pixels; `source` gives each item's
   * element (null = not ready, drawn as nothing). */
  draw(layers: Layer[], width: number, height: number, source: (itemId: string) => Drawable | null) {
    const { gl, canvas, uniforms: u } = this;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const cw = Math.max(1, Math.round(canvas.clientWidth * dpr));
    const ch = Math.max(1, Math.round(canvas.clientHeight * dpr));
    if (canvas.width !== cw || canvas.height !== ch) {
      canvas.width = cw;
      canvas.height = ch;
    }
    gl.viewport(0, 0, cw, ch);
    gl.clearColor(0, 0, 0, 1);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(u.u_out, width, height);
    gl.uniform1i(u.u_tex, 0);
    for (const layer of layers) {
      const element = source(layer.itemId);
      if (!element || !this.bind(element)) continue;
      gl.uniform4f(u.u_pane, layer.cx, layer.cy, layer.width, layer.height);
      gl.uniform1f(u.u_rot, (layer.rotation * Math.PI) / 180);
      gl.uniform1f(u.u_opacity, layer.opacity);
      const look = layer.look;
      let grade = 0;
      if (look) {
        const eq = look.brightness !== 0 || look.contrast !== 1 || look.saturation !== 1;
        const temp = look.kelvin !== 6500;
        grade = eq && temp ? 2 : eq ? 1 : temp ? 3 : 0;
        gl.uniform3f(u.u_eq, look.brightness, look.contrast, look.saturation);
        const [r, g, b] = kelvinToRgb(look.kelvin);
        gl.uniform3f(u.u_temp, r, g, b);
      }
      gl.uniform1i(u.u_grade, grade);
      const mask = layer.mask;
      gl.uniform1i(u.u_mask, mask ? { "wipe-left": 1, "wipe-right": 2, dissolve: 3 }[mask.kind] : 0);
      gl.uniform1f(u.u_progress, mask?.progress ?? 0);
      for (const quad of layer.quads) {
        gl.uniform4f(u.u_dst, ...quad.dst);
        gl.uniform4f(u.u_uv, ...quad.uv);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      }
    }
  }

  /** Bind the element's texture, uploading a new frame when there is one. */
  private bind(element: Drawable): boolean {
    const { gl } = this;
    const video = element instanceof HTMLVideoElement ? element : null;
    if (video ? video.readyState < 2 || !video.videoWidth : !(element as HTMLImageElement).complete) return false;
    let texture = this.textures.get(element);
    if (!texture) {
      texture = gl.createTexture()!;
      this.created.push(texture);
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      this.textures.set(element, texture);
    }
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    const stamp = video ? video.currentTime : 1;
    // Videos upload every frame while playing; a paused one only when it moved.
    if (this.uploaded.get(element) !== stamp || (video && !video.paused)) {
      try {
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, element);
        this.uploaded.set(element, stamp);
      } catch {
        return false; // a cross-origin or broken frame
      }
    }
    return true;
  }

  /** Frees what this compositor made. The context itself stays alive: a canvas has one
   * context for life, and React's StrictMode remounts reuse the canvas (losing the
   * context there left the next compositor unable to compile a shader). */
  dispose() {
    const gl = this.gl;
    for (const texture of this.created) gl.deleteTexture(texture);
    this.created = [];
    gl.deleteBuffer(this.buffer);
    gl.deleteProgram(this.program);
  }
}

function link(gl: WebGL2RenderingContext, vs: string, fs: string): WebGLProgram {
  const compile = (type: number, src: string) => {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, src);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      const why = gl.isContextLost() ? "the graphics context was lost" : gl.getShaderInfoLog(shader) || "unknown error";
      throw new Error(`The preview's ${type === gl.VERTEX_SHADER ? "vertex" : "fragment"} shader didn't compile: ${why}`);
    }
    return shader;
  };
  const program = gl.createProgram()!;
  gl.attachShader(program, compile(gl.VERTEX_SHADER, vs));
  gl.attachShader(program, compile(gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) ?? "link");
  return program;
}
