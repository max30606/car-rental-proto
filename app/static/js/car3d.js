import * as THREE from 'three';
import { OrbitControls } from '../vendor/three/controls/OrbitControls.js';
import { GLTFLoader } from '../vendor/three/loaders/GLTFLoader.js';
import { DRACOLoader } from '../vendor/three/loaders/DRACOLoader.js';
import { RGBELoader } from '../vendor/three/loaders/RGBELoader.js';
import { RoomEnvironment } from '../vendor/three/environments/RoomEnvironment.js';

const MODEL_URL = '/static/models/showroom_gt.glb';
const AO_TEXTURE_URL = '/static/models/showroom_gt_ao.png';
const HDR_ENV_URL = '/static/models/studio_env.hdr';
const DRACO_PATH = '/static/vendor/draco/';

function hideLoader() {
  const loader = document.getElementById('car3d-loader');
  if (!loader) return;
  loader.classList.add('is-hidden');
  loader.style.display = 'none';
  loader.setAttribute('aria-hidden', 'true');
}

function showFallback(stage, message = '3D preview unavailable') {
  hideLoader();
  if (stage.querySelector('.car3d-fallback')) return;

  const fallback = document.createElement('div');
  fallback.className = 'car3d-fallback';
  fallback.style.cssText = [
    'position:absolute',
    'inset:0',
    'display:flex',
    'flex-direction:column',
    'align-items:center',
    'justify-content:center',
    'gap:6px',
    'padding:24px',
    'text-align:center',
    'color:#6E6E73',
    'font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Inter",sans-serif',
    'font-size:14px',
    'letter-spacing:-0.01em',
  ].join(';');

  const title = document.createElement('span');
  title.style.color = '#1D1D1F';
  title.style.fontWeight = '600';
  title.textContent = 'ApexDrive Showroom GT';

  const subtitle = document.createElement('span');
  subtitle.textContent = message;

  fallback.append(title, subtitle);
  stage.appendChild(fallback);
}

function createContactShadowTexture(image) {
  try {
    const canvas = document.createElement('canvas');
    const w = (canvas.width = image.naturalWidth || image.width);
    const h = (canvas.height = image.naturalHeight || image.height);
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;

    ctx.drawImage(image, 0, 0);
    const imgData = ctx.getImageData(0, 0, w, h);
    const pixels = imgData.data;

    for (let y = 0; y < h; y += 1) {
      const ny = (y / (h - 1)) * 2 - 1;
      for (let x = 0; x < w; x += 1) {
        const nx = (x / (w - 1)) * 2 - 1;
        const idx = (y * w + x) * 4;
        const luma = (pixels[idx] * 0.299 + pixels[idx + 1] * 0.587 + pixels[idx + 2] * 0.114) / 255;

        // Remove near-white backdrop & feather smoothly to 0 before plane edges so zero rectangle ever shows
        const rawAlpha = luma >= 0.92 ? 0 : (0.92 - luma) / 0.92;
        const edgeDist = Math.hypot(nx, ny);
        const edgeFade = Math.max(0, Math.min(1, (0.95 - edgeDist) / 0.35));
        const alpha = Math.max(0, Math.min(255, Math.round(rawAlpha * edgeFade * 225)));

        pixels[idx] = 20;
        pixels[idx + 1] = 20;
        pixels[idx + 2] = 24;
        pixels[idx + 3] = alpha;
      }
    }

    ctx.putImageData(imgData, 0, 0);
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.needsUpdate = true;
    return tex;
  } catch {
    return null;
  }
}

function initShowroom() {
  const stage = document.getElementById('hero-car-stage');
  if (!stage) return;

  if (getComputedStyle(stage).position === 'static') {
    stage.style.position = 'relative';
  }

  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: 'high-performance',
    });
  } catch {
    showFallback(stage);
    return;
  }

  const initialWidth = Math.max(stage.clientWidth, 320);
  const initialHeight = Math.max(stage.clientHeight, 340);

  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(initialWidth, initialHeight, false);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const canvas = renderer.domElement;
  canvas.style.position = 'absolute';
  canvas.style.inset = '0';
  canvas.style.width = '100%';
  canvas.style.height = '100%';
  canvas.style.display = 'block';
  canvas.style.touchAction = 'pan-y';
  canvas.style.cursor = 'grab';
  canvas.setAttribute('aria-label', 'Interactive 3D Showroom GT');
  stage.prepend(canvas);

  const setGrabbing = () => {
    canvas.style.cursor = 'grabbing';
  };
  const setGrab = () => {
    canvas.style.cursor = 'grab';
  };
  canvas.addEventListener('pointerdown', setGrabbing);
  window.addEventListener('pointerup', setGrab);
  window.addEventListener('pointercancel', setGrab);

  const scene = new THREE.Scene();

  // Studio HDRI environment with RoomEnvironment fallback
  const pmremGenerator = new THREE.PMREMGenerator(renderer);
  pmremGenerator.compileEquirectangularShader();
  let envRT = null;

  const applyFallbackEnvironment = () => {
    if (envRT) return;
    const roomEnvironment = new RoomEnvironment();
    envRT = pmremGenerator.fromScene(roomEnvironment, 0.04);
    scene.environment = envRT.texture;
    scene.environmentIntensity = 1.45;
    roomEnvironment.dispose();
  };

  // Seed fallback immediately so initial frames are lit even before HDR finishes decoding
  applyFallbackEnvironment();

  const rgbeLoader = new RGBELoader();
  rgbeLoader.load(
    HDR_ENV_URL,
    (hdrTexture) => {
      const hdrRT = pmremGenerator.fromEquirectangular(hdrTexture);
      if (envRT) envRT.dispose();
      envRT = hdrRT;
      scene.environment = envRT.texture;
      scene.environmentIntensity = 1.45;
      hdrTexture.dispose();
      pmremGenerator.dispose();
    },
    undefined,
    () => {
      applyFallbackEnvironment();
      pmremGenerator.dispose();
    }
  );

  // 3-point Apple studio lighting (overhead softbox keeps shadow centered beneath chassis)
  const keyLight = new THREE.DirectionalLight(0xffffff, 2.35);
  keyLight.position.set(1.6, 12.5, 1.8);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(2048, 2048);
  keyLight.shadow.camera.left = -7;
  keyLight.shadow.camera.right = 7;
  keyLight.shadow.camera.top = 7;
  keyLight.shadow.camera.bottom = -7;
  keyLight.shadow.camera.near = 1;
  keyLight.shadow.camera.far = 30;
  keyLight.shadow.bias = -0.0004;
  keyLight.shadow.radius = 8;
  scene.add(keyLight);

  const fillLight = new THREE.DirectionalLight(0xeef4ff, 0.95);
  fillLight.position.set(-6, 4.5, -4);
  scene.add(fillLight);

  const rimLight = new THREE.DirectionalLight(0xfff6eb, 0.75);
  rimLight.position.set(0, 3.5, -7);
  scene.add(rimLight);

  // Telephoto studio camera & responsive non-clipping 360° turntable orbit
  const camera = new THREE.PerspectiveCamera(32, initialWidth / initialHeight, 0.1, 100);
  camera.position.set(4.0, 1.2, 4.2);

  const controls = new OrbitControls(camera, canvas);
  controls.target.set(0, 0.44, 0.05);
  controls.enableDamping = true;
  controls.dampingFactor = 0.045;
  controls.enableRotate = true;
  controls.rotateSpeed = 0.85;
  controls.enableZoom = false;
  controls.enablePan = false;
  controls.autoRotate = true;
  controls.autoRotateSpeed = 0.75;
  controls.minPolarAngle = Math.PI / 9;
  controls.maxPolarAngle = Math.PI / 2.05;

  let currentAspect = initialWidth / initialHeight;

  function computeTargetDistance(aspectRatio, polarAngle) {
    const safeAspect = Math.max(aspectRatio, 0.55);
    const tanHalfV = Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2);
    const tanHalfH = tanHalfV * safeAspect;
    const projHalfV = 2.42 * Math.cos(polarAngle) + 0.85 * Math.sin(polarAngle);
    const distV = (projHalfV / tanHalfV) * 1.18;
    const distH = (2.38 / tanHalfH) * 1.18;
    return Math.max(6.0, distV, distH);
  }

  const orbitDir = new THREE.Vector3();
  let currentDist = computeTargetDistance(currentAspect, controls.getPolarAngle());

  function applyCameraDistance(dist) {
    orbitDir.copy(camera.position).sub(controls.target);
    if (orbitDir.lengthSq() < 1e-6) {
      orbitDir.set(4.0, 0.76, 4.15);
    }
    orbitDir.normalize();
    camera.position.copy(controls.target).addScaledVector(orbitDir, dist);
    controls.minDistance = dist;
    controls.maxDistance = dist;
    controls.update();
  }

  applyCameraDistance(currentDist);

  // Seamless shadow-catching studio floor
  const shadowFloor = new THREE.Mesh(
    new THREE.PlaneGeometry(40, 40),
    new THREE.ShadowMaterial({ opacity: 0.1, color: 0x1d1d1f })
  );
  shadowFloor.rotation.x = -Math.PI / 2;
  shadowFloor.position.y = 0;
  shadowFloor.receiveShadow = true;
  scene.add(shadowFloor);

  // Multi-part physical automotive materials (Deep Pacific finish)
  const bodyMaterial = new THREE.MeshPhysicalMaterial({
    color: 0x1e354d,
    metalness: 0.78,
    roughness: 0.16,
    clearcoat: 1.0,
    clearcoatRoughness: 0.025,
    ior: 1.52,
    reflectivity: 1.0,
    envMapIntensity: 1.65,
  });

  const alloyMaterial = new THREE.MeshPhysicalMaterial({
    color: 0xe2e4e8,
    metalness: 0.96,
    roughness: 0.14,
    clearcoat: 0.4,
    envMapIntensity: 1.9,
  });

  const tireMaterial = new THREE.MeshStandardMaterial({
    color: 0x161618,
    metalness: 0.04,
    roughness: 0.88,
    envMapIntensity: 0.4,
  });

  const glassMaterial = new THREE.MeshPhysicalMaterial({
    color: 0x181c22,
    metalness: 0.05,
    roughness: 0.04,
    transmission: 0.82,
    ior: 1.5,
    thickness: 0.25,
    transparent: true,
    envMapIntensity: 2.0,
  });

  const taillightMaterial = new THREE.MeshPhysicalMaterial({
    color: 0x8b0a12,
    emissive: 0x4a0408,
    emissiveIntensity: 0.65,
    roughness: 0.08,
    clearcoat: 1.0,
  });

  const carbonMaterial = new THREE.MeshPhysicalMaterial({
    color: 0x18191c,
    metalness: 0.35,
    roughness: 0.24,
    clearcoat: 0.85,
  });

  const anodizedMaterial = new THREE.MeshStandardMaterial({
    color: 0x111214,
    metalness: 0.4,
    roughness: 0.62,
  });

  // Ground contact AO plane
  const aoMaterial = new THREE.MeshBasicMaterial({
    color: 0xffffff,
    transparent: true,
    opacity: 0.78,
    depthWrite: false,
    side: THREE.FrontSide,
  });

  const textureLoader = new THREE.TextureLoader();
  let contactShadowTexture = textureLoader.load(AO_TEXTURE_URL, (loadedTex) => {
    const alphaShadow = createContactShadowTexture(loadedTex.image);
    if (alphaShadow) {
      loadedTex.dispose();
      contactShadowTexture = alphaShadow;
      aoMaterial.map = alphaShadow;
      aoMaterial.blending = THREE.NormalBlending;
    } else {
      aoMaterial.map = loadedTex;
      aoMaterial.blending = THREE.MultiplyBlending;
    }
    aoMaterial.toneMapped = false;
    aoMaterial.needsUpdate = true;
  });

  const dracoLoader = new DRACOLoader();
  dracoLoader.setDecoderPath(DRACO_PATH);

  const gltfLoader = new GLTFLoader();
  gltfLoader.setDRACOLoader(dracoLoader);

  const alloyPartNames = new Set(['rim_fl', 'rim_fr', 'rim_rl', 'rim_rr', 'nuts', 'chrome', 'metal']);

  gltfLoader.load(
    MODEL_URL,
    (gltf) => {
      const carModel = gltf.scene.children[0] || gltf.scene;

      carModel.traverse((child) => {
        if (!child.isMesh) return;
        child.castShadow = true;
        child.receiveShadow = true;

        const name = child.name;
        const matName = child.material && child.material.name ? child.material.name : '';

        if (name === 'body' || matName === 'Body_Color') {
          child.material = bodyMaterial;
        } else if (alloyPartNames.has(name)) {
          child.material = alloyMaterial;
        } else if (name === 'tire') {
          child.material = tireMaterial;
        } else if (name === 'glass' || matName === 'Glass_Gray') {
          child.material = glassMaterial;
        } else if (name === 'lights_red' || matName === 'Taillight_Glass') {
          child.material = taillightMaterial;
        } else if (name === 'carbon_fibre_trim' || name === 'carbon fibre') {
          child.material = carbonMaterial;
        } else if (name === 'grills' || name === 'wipers') {
          child.material = anodizedMaterial;
        } else if ((name === 'leather' || name === 'interior_dark') && child.material) {
          child.material.roughness = 0.8;
          child.material.metalness = 0.04;
          child.material.needsUpdate = true;
        }
      });

      const shadowPlane = new THREE.Mesh(
        new THREE.PlaneGeometry(3.2, 5.8),
        aoMaterial
      );
      shadowPlane.rotation.x = -Math.PI / 2;
      shadowPlane.position.y = 0.002;
      shadowPlane.renderOrder = 2;
      carModel.add(shadowPlane);

      scene.add(carModel);
      dracoLoader.dispose();
      hideLoader();
    },
    undefined,
    () => {
      dracoLoader.dispose();
      showFallback(stage, '3D model failed to load');
    }
  );

  function handleResize() {
    const width = stage.clientWidth;
    const height = stage.clientHeight;
    if (!width || !height) return;
    currentAspect = width / height;
    camera.aspect = currentAspect;
    camera.updateProjectionMatrix();
    currentDist = computeTargetDistance(currentAspect, controls.getPolarAngle());
    applyCameraDistance(currentDist);
    renderer.setSize(width, height, false);
  }

  let resizeObserver = null;
  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(handleResize);
    resizeObserver.observe(stage);
  }
  window.addEventListener('resize', handleResize);

  let lastTime = performance.now();
  let animationFrameId = 0;

  function renderFrame(now) {
    animationFrameId = requestAnimationFrame(renderFrame);
    const delta = Math.min((now - lastTime) / 1000, 0.05);
    lastTime = now;

    const targetDist = computeTargetDistance(currentAspect, controls.getPolarAngle());
    currentDist += (targetDist - currentDist) * Math.min(1, delta * 9);
    controls.minDistance = currentDist;
    controls.maxDistance = currentDist;

    controls.update();
    renderer.render(scene, camera);
  }

  animationFrameId = requestAnimationFrame(renderFrame);

  canvas.addEventListener(
    'webglcontextlost',
    (event) => {
      event.preventDefault();
      cancelAnimationFrame(animationFrameId);
      showFallback(stage, 'WebGL context lost');
    },
    false
  );

  window.addEventListener(
    'pagehide',
    () => {
      cancelAnimationFrame(animationFrameId);
      if (resizeObserver) resizeObserver.disconnect();
      window.removeEventListener('resize', handleResize);
      canvas.removeEventListener('pointerdown', setGrabbing);
      window.removeEventListener('pointerup', setGrab);
      window.removeEventListener('pointercancel', setGrab);
      controls.dispose();
      if (envRT) envRT.dispose();
      if (contactShadowTexture) contactShadowTexture.dispose();
      renderer.dispose();
    },
    { once: true }
  );
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initShowroom, { once: true });
} else {
  initShowroom();
}
