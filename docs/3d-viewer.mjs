const $ = id => document.getElementById(id);
const container = $("city3d");
const statusEl = $("viewerStatus");
const badgeEl = $("viewerDataBadge");
const infoEl = $("roofInfo");

let THREE, renderer, scene, camera, controls;
let cityGroup, routeGroup, routeCurve, aircraft;
let selectables = [];
let realDataLoaded = false;
let sceneBounds = {minX:-500,maxX:500,minY:0,maxY:120,minZ:-350,maxZ:350};
let progress = 0;
let playing = false;
let playbackSpeed = 1;
let routeOffset = 80;
let lastFrame = performance.now();

function setStatus(message) {
  if (statusEl) statusEl.textContent = message;
}
function setBadge(message, real) {
  if (!badgeEl) return;
  badgeEl.textContent = message;
  badgeEl.className = "viewer-badge " + (real ? "is-real" : "is-demo");
}
function finite(value) {
  return typeof value === "number" && Number.isFinite(value);
}
function format(value, digits = 1) {
  return finite(value) ? value.toFixed(digits) : "Not available";
}
function collectCoordinates(value, out = []) {
  if (!Array.isArray(value)) return out;
  if (value.length >= 3 && value.slice(0,3).every(finite)) {
    out.push(value);
    return out;
  }
  for (const child of value) collectCoordinates(child, out);
  return out;
}
function geometryPolygons(geometry) {
  if (!geometry) return [];
  if (geometry.type === "Polygon") return [geometry.coordinates];
  if (geometry.type === "MultiPolygon") return geometry.coordinates;
  return [];
}
function clearGroup(group) {
  if (!group) return;
  while (group.children.length) {
    const child = group.children[group.children.length - 1];
    group.remove(child);
    child.geometry?.dispose?.();
    if (Array.isArray(child.material)) child.material.forEach(m => m.dispose?.());
    else child.material?.dispose?.();
  }
}
function slopeColor(value, mode, elevationRange) {
  if (mode === "monochrome") return new THREE.Color("#55cbb2");
  let t = 0.5;
  if (mode === "elevation" && finite(value)) {
    t = Math.max(0, Math.min(1, (value - elevationRange[0]) / Math.max(0.001, elevationRange[1] - elevationRange[0])));
  } else if (finite(value)) {
    t = Math.max(0, Math.min(1, value / 50));
  }
  return new THREE.Color().setHSL(0.57 - 0.42 * t, 0.72, 0.48);
}
function makeRoofMesh(feature, toVector, elevationRange) {
  const polygons = geometryPolygons(feature.geometry);
  const props = feature.properties || {};
  let created = null;
  for (const rings of polygons) {
    if (!Array.isArray(rings) || !rings.length) continue;
    const outer = rings[0].slice(0, -1);
    const holes = rings.slice(1).map(ring => ring.slice(0, -1));
    if (outer.length < 3 || outer.some(c => c.length < 3)) continue;
    if (holes.some(ring => ring.some(c => c.length < 3))) continue;
    const contour = outer.map(c => new THREE.Vector2(c[0], c[1]));
    const holeContours = holes.map(ring => ring.map(c => new THREE.Vector2(c[0], c[1])));
    let triangles;
    try {
      triangles = THREE.ShapeUtils.triangulateShape(contour, holeContours);
    } catch {
      continue;
    }
    const flat = outer.concat(...holes);
    const vertices = [];
    for (const triangle of triangles) {
      for (const index of triangle) {
        const c = flat[index];
        const p = toVector(c);
        vertices.push(p.x, p.y, p.z);
      }
    }
    if (!vertices.length) continue;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(vertices, 3));
    geometry.computeVertexNormals();
    const colourValue = $("viewerLayer")?.value === "elevation"
      ? ((props.z_min_m ?? 0) + (props.z_max_m ?? 0)) / 2
      : props.roof_slope_deg;
    const material = new THREE.MeshStandardMaterial({
      color: slopeColor(colourValue, $("viewerLayer")?.value || "slope", elevationRange),
      roughness: 0.84,
      metalness: 0.08,
      side: THREE.DoubleSide
    });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.userData = props;
    mesh.userData.realCityGML = true;
    cityGroup.add(mesh);
    selectables.push(mesh);
    created = mesh;
  }
  return created;
}
function makeSyntheticCity() {
  clearGroup(cityGroup);
  selectables = [];
  const widths = [72, 88, 64, 94, 70, 82, 62, 100, 76, 86, 66, 92];
  let index = 0;
  for (let row = 0; row < 4; row++) {
    for (let col = 0; col < 5; col++) {
      const width = widths[index % widths.length];
      const depth = 46 + ((index * 13) % 28);
      const height = 28 + ((index * 29) % 94);
      const x = (col - 2) * 145 + (row % 2) * 25;
      const z = (row - 1.5) * 135;
      const geometry = new THREE.BoxGeometry(width, height, depth);
      const material = new THREE.MeshStandardMaterial({
        color: slopeColor((index * 7) % 50, "slope", [0, 140]),
        roughness: 0.82,
        metalness: 0.06
      });
      const building = new THREE.Mesh(geometry, material);
      building.position.set(x, height / 2, z);
      building.userData = {
        building_key: "SYNTH-BUILDING-" + String(index + 1).padStart(3, "0"),
        roof_slope_deg: (index * 7) % 50,
        z_min_m: height,
        z_max_m: height,
        plan_area_m2: width * depth,
        realCityGML: false
      };
      cityGroup.add(building);
      selectables.push(building);
      index++;
    }
  }
  sceneBounds = {minX:-450,maxX:450,minY:0,maxY:125,minZ:-330,maxZ:330};
  realDataLoaded = false;
  setBadge("ILLUSTRATIVE 3D PREVIEW", false);
  setStatus("Synthetic 3D city preview is active. Publish the browser-sized CityGML sample to display measured roof surfaces.");
}
function createAircraft() {
  const craft = new THREE.Group();
  const bodyMat = new THREE.MeshStandardMaterial({color:0xe9f5f6,metalness:0.38,roughness:0.34});
  const darkMat = new THREE.MeshStandardMaterial({color:0x173344,metalness:0.5,roughness:0.3});
  const rotorMat = new THREE.MeshStandardMaterial({color:0x66e5c4,emissive:0x1b8c75,emissiveIntensity:0.45});
  const body = new THREE.Mesh(new THREE.BoxGeometry(22,5,8), bodyMat);
  craft.add(body);
  const cabin = new THREE.Mesh(new THREE.SphereGeometry(5,16,10), darkMat);
  cabin.scale.set(1.05,0.48,0.78);
  cabin.position.set(2,2.1,0);
  craft.add(cabin);
  const armA = new THREE.Mesh(new THREE.BoxGeometry(38,1.3,1.5), bodyMat);
  const armB = new THREE.Mesh(new THREE.BoxGeometry(1.5,1.3,38), bodyMat);
  armA.position.y = 1.3;
  armB.position.y = 1.3;
  craft.add(armA, armB);
  for (const x of [-16,16]) {
    for (const z of [-16,16]) {
      const rotor = new THREE.Mesh(new THREE.TorusGeometry(5.5,0.65,5,22), rotorMat);
      rotor.rotation.x = Math.PI / 2;
      rotor.position.set(x,2.3,z);
      craft.add(rotor);
      const hub = new THREE.Mesh(new THREE.CylinderGeometry(1.1,1.1,2,10), darkMat);
      hub.position.set(x,2.3,z);
      craft.add(hub);
    }
  }
  return craft;
}
function makeRoute() {
  if (routeGroup) {
    scene.remove(routeGroup);
    clearGroup(routeGroup);
  }
  routeGroup = new THREE.Group();
  const width = Math.max(300, sceneBounds.maxX - sceneBounds.minX);
  const depth = Math.max(300, sceneBounds.maxZ - sceneBounds.minZ);
  const cruiseY = sceneBounds.maxY + routeOffset;
  const start = new THREE.Vector3(sceneBounds.minX + width * 0.12, cruiseY, sceneBounds.minZ + depth * 0.78);
  const end = new THREE.Vector3(sceneBounds.maxX - width * 0.13, cruiseY + 8, sceneBounds.maxZ - depth * 0.18);
  routeCurve = new THREE.CatmullRomCurve3([
    start,
    new THREE.Vector3(sceneBounds.minX + width * 0.38, cruiseY + 24, sceneBounds.minZ + depth * 0.58),
    new THREE.Vector3(sceneBounds.minX + width * 0.63, cruiseY + 12, sceneBounds.minZ + depth * 0.38),
    end
  ]);
  const lineGeometry = new THREE.BufferGeometry().setFromPoints(routeCurve.getPoints(180));
  const lineMaterial = new THREE.LineDashedMaterial({color:0x5ce8c0,dashSize:22,gapSize:12,linewidth:2});
  const line = new THREE.Line(lineGeometry,lineMaterial);
  line.computeLineDistances();
  routeGroup.add(line);
  const markerMaterial = new THREE.MeshStandardMaterial({color:0x6fe1bd,emissive:0x1b8c75,emissiveIntensity:0.8});
  const markerGeometry = new THREE.SphereGeometry(8,18,12);
  const startMarker = new THREE.Mesh(markerGeometry,markerMaterial);
  const endMarker = new THREE.Mesh(markerGeometry,markerMaterial);
  startMarker.position.copy(start);
  endMarker.position.copy(end);
  routeGroup.add(startMarker,endMarker);
  aircraft = createAircraft();
  routeGroup.add(aircraft);
  scene.add(routeGroup);
  aircraft.position.copy(routeCurve.getPointAt(progress));
  const direction = routeCurve.getTangentAt(progress);
  aircraft.rotation.y = Math.atan2(direction.x,direction.z);
  routeGroup.visible = $("showRoute")?.checked !== false;
  $("flightOffsetOut").textContent = "+" + routeOffset + " m above the highest displayed roof (illustrative)";
  $("flightDistance").textContent = Math.round(routeCurve.getLength()) + " m scene path";
}
function applyLayer() {
  const mode = $("viewerLayer")?.value || "slope";
  for (const mesh of selectables) {
    const p = mesh.userData || {};
    const value = mode === "elevation"
      ? ((p.z_min_m ?? 0) + (p.z_max_m ?? 0)) / 2
      : p.roof_slope_deg;
    mesh.material.color.copy(slopeColor(value,mode,[0,sceneBounds.maxY]));
  }
}
function showSelection(mesh) {
  const p = mesh.userData || {};
  if (!mesh) {
    infoEl.textContent = "Select a roof surface or building mass in the 3D scene.";
    return;
  }
  if (p.realCityGML) {
    infoEl.textContent =
      "Building: " + (p.building_key || "ID not available") +
      " · Roof: " + (p.roof_surface_key || p.roof_polygon_key || "ID not available") +
      " · Plan area: " + format(p.plan_area_m2,1) + " m²" +
      " · Roof slope: " + format(p.roof_slope_deg,1) + "°" +
      " · Elevation: " + format(p.z_min_m,1) + "–" + format(p.z_max_m,1) + " m N2000" +
      " · Source: City of Helsinki 2019 CityGML. Roof geometry only; no structural or operational approval.";
  } else {
    infoEl.textContent =
      "Illustrative building: " + (p.building_key || "synthetic") +
      " · Assumed height: " + format(p.z_min_m,0) + " m" +
      " · Assumed roof slope: " + format(p.roof_slope_deg,0) + "°. This is a synthetic fallback, not observed Helsinki geometry.";
  }
}
async function loadRealPreview() {
  const response = await fetch("./data/kalasatama_roofs_preview_3d.geojson",{cache:"no-store"});
  if (!response.ok) throw new Error("No browser-sized CityGML preview has been published yet.");
  const data = await response.json();
  const features = (data.features || []).filter(feature => {
    const coords = collectCoordinates(feature.geometry?.coordinates,[]);
    return coords.length >= 3;
  });
  if (!features.length) throw new Error("The published preview contains no 3D roof coordinates.");
  const all = [];
  for (const feature of features) collectCoordinates(feature.geometry.coordinates,all);
  const lon0 = all.reduce((sum,c)=>sum+c[0],0) / all.length;
  const lat0 = all.reduce((sum,c)=>sum+c[1],0) / all.length;
  const zBase = Math.min(...all.map(c=>c[2]));
  const lonScale = 111320 * Math.cos(lat0 * Math.PI / 180);
  const toVector = c => new THREE.Vector3((c[0]-lon0)*lonScale,c[2]-zBase,-(c[1]-lat0)*111320);
  const elevationRange = [zBase,Math.max(...all.map(c=>c[2]))];
  const localPoints = all.map(toVector);
  sceneBounds = {
    minX:Math.min(...localPoints.map(p=>p.x)),
    maxX:Math.max(...localPoints.map(p=>p.x)),
    minY:0,
    maxY:Math.max(...localPoints.map(p=>p.y)),
    minZ:Math.min(...localPoints.map(p=>p.z)),
    maxZ:Math.max(...localPoints.map(p=>p.z))
  };
  clearGroup(cityGroup);
  selectables = [];
  for (const feature of features) makeRoofMesh(feature,toVector,elevationRange);
  if (!selectables.length) throw new Error("No valid 3D roof meshes could be constructed.");
  realDataLoaded = true;
  setBadge("CITY OF HELSINKI · REAL 3D ROOFS",true);
  setStatus("Loaded " + selectables.length.toLocaleString() + " semantic 3D roof polygons from the 2019 Kalasatama CityGML preview. This is a local pilot, not a citywide model.");
  $("viewerSourceCount").textContent = selectables.length.toLocaleString() + " roof polygons";
  $("viewerSourceVintage").textContent = data.metadata?.source_vintage || "2019-03-26";
  $("viewerSourceLicense").textContent = data.metadata?.source_license || "CC BY 4.0";
  $("viewerSourceAttribution").textContent = data.metadata?.attribution || "City of Helsinki";
}
async function init() {
  if (!container) return;
  try {
    THREE = await import("three");
    const controlsModule = await import("https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/controls/OrbitControls.js");
    const OrbitControls = controlsModule.OrbitControls;
    scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0b1520);
    scene.fog = new THREE.Fog(0x0b1520,1400,4200);
    camera = new THREE.PerspectiveCamera(42,1,0.1,8000);
    camera.position.set(1050,850,1250);
    renderer = new THREE.WebGLRenderer({antialias:true,alpha:false});
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1,2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.setSize(container.clientWidth,container.clientHeight,false);
    renderer.domElement.setAttribute("aria-label","Interactive 3D roof geometry and illustrative eVTOL route");
    container.appendChild(renderer.domElement);
    controls = new OrbitControls(camera,renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.06;
    controls.maxPolarAngle = Math.PI * 0.48;
    controls.minDistance = 150;
    controls.maxDistance = 4000;
    scene.add(new THREE.HemisphereLight(0xbde9ed,0x172536,2.0));
    const keyLight = new THREE.DirectionalLight(0xffffff,2.5);
    keyLight.position.set(-500,1000,650);
    scene.add(keyLight);
    const fillLight = new THREE.DirectionalLight(0x52cdb4,0.8);
    fillLight.position.set(800,350,-500);
    scene.add(fillLight);
    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(2600,2200),
      new THREE.MeshStandardMaterial({color:0x101f2a,roughness:1,metalness:0})
    );
    ground.rotation.x = -Math.PI/2;
    ground.position.y = -4;
    scene.add(ground);
    const grid = new THREE.GridHelper(2400,48,0x315160,0x203846);
    grid.position.y = -2.5;
    scene.add(grid);
    cityGroup = new THREE.Group();
    scene.add(cityGroup);
    makeSyntheticCity();
    try {
      await loadRealPreview();
    } catch (error) {
      $("viewerSourceCount").textContent = "Not yet published";
      $("viewerSourceVintage").textContent = "2019 CityGML";
      $("viewerSourceLicense").textContent = "CC BY 4.0";
      $("viewerSourceAttribution").textContent = "City of Helsinki";
      setBadge("ILLUSTRATIVE 3D PREVIEW",false);
      setStatus("Synthetic 3D model shown until the real CityGML preview is published. " + error.message);
    }
    makeRoute();
    controls.target.set(
      (sceneBounds.minX+sceneBounds.maxX)/2,
      Math.max(20,sceneBounds.maxY*0.42),
      (sceneBounds.minZ+sceneBounds.maxZ)/2
    );
    camera.position.set(
      sceneBounds.maxX-sceneBounds.minX+650,
      Math.max(450,sceneBounds.maxY+700),
      sceneBounds.maxZ-sceneBounds.minZ+850
    );
    controls.update();
    $("flightPlay").addEventListener("click",()=>{
      playing = !playing;
      $("flightPlay").textContent = playing ? "Pause flight" : "Play flight";
    });
    $("flightReset").addEventListener("click",()=>{
      progress = 0;
      playing = false;
      $("flightPlay").textContent = "Play flight";
      if (aircraft && routeCurve) aircraft.position.copy(routeCurve.getPointAt(0));
    });
    $("flightSpeed").addEventListener("input",event=>{
      playbackSpeed = Number(event.target.value);
      $("flightSpeedOut").textContent = playbackSpeed.toFixed(1) + "×";
    });
    $("flightOffset").addEventListener("input",event=>{
      routeOffset = Number(event.target.value);
      makeRoute();
    });
    $("showRoute").addEventListener("change",event=>{
      if (routeGroup) routeGroup.visible = event.target.checked;
    });
    $("viewerLayer").addEventListener("change",applyLayer);
    $("viewerResetCamera").addEventListener("click",()=>{
      controls.target.set(
        (sceneBounds.minX+sceneBounds.maxX)/2,
        Math.max(20,sceneBounds.maxY*0.42),
        (sceneBounds.minZ+sceneBounds.maxZ)/2
      );
      camera.position.set(sceneBounds.maxX-sceneBounds.minX+650,Math.max(450,sceneBounds.maxY+700),sceneBounds.maxZ-sceneBounds.minZ+850);
      controls.update();
    });
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    renderer.domElement.addEventListener("click",event=>{
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((event.clientX-rect.left)/rect.width)*2-1;
      pointer.y = -((event.clientY-rect.top)/rect.height)*2+1;
      raycaster.setFromCamera(pointer,camera);
      const hit = raycaster.intersectObjects(selectables,false)[0];
      if (hit) showSelection(hit.object);
    });
    const resize = () => {
      if (!renderer || !camera) return;
      const width = Math.max(1,container.clientWidth);
      const height = Math.max(1,container.clientHeight);
      camera.aspect = width/height;
      camera.updateProjectionMatrix();
      renderer.setSize(width,height,false);
    };
    if (globalThis.ResizeObserver) new ResizeObserver(resize).observe(container);
    else window.addEventListener("resize",resize);
    function animate(now) {
      requestAnimationFrame(animate);
      const delta = Math.min(0.05,(now-lastFrame)/1000);
      lastFrame = now;
      if (playing && routeCurve && aircraft) {
        progress = (progress + delta * playbackSpeed * 0.075) % 1;
        aircraft.position.copy(routeCurve.getPointAt(progress));
        const direction = routeCurve.getTangentAt(progress);
        aircraft.rotation.y = Math.atan2(direction.x,direction.z);
      }
      controls.update();
      renderer.render(scene,camera);
    }
    requestAnimationFrame(animate);
  } catch (error) {
    setStatus("The 3D viewer could not start: " + error.message);
    setBadge("3D ENGINE ERROR",false);
  }
}
init();
