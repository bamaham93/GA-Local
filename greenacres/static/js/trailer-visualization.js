/**
 * Step-deck trailer 3D visualization using Three.js
 * Renders a 53ft step-deck trailer with assigned items
 */

class TrailerVisualization {
  constructor(containerId, data = {}) {
    this.containerId = containerId;
    this.container = document.getElementById(containerId);
    if (!this.container) {
      console.error(`Container with id "${containerId}" not found`);
      return;
    }

    // Trailer dimensions (in feet)
    this.trailerSpecs = {
      lowerDeckLength: 43,
      topDeckLength: 10,
      totalLength: 53,
      lowerDeckHeight: 34 / 12, // 34 inches -> feet
      topDeckHeight: 54 / 12, // 54 inches -> feet
      stepLocation: 10, // where top deck ends
      trailerWidth: 8.5, // standard 53ft trailer width
    };

    // Merge trailer specifications from data if provided
    if (data.trailer) {
      Object.assign(this.trailerSpecs, data.trailer);
    }

    // Items to render
    this.items = data.items || [];
    this.constraints = data.constraints || {};
    this.itemColors = {
      shed: 0x0066cc,
      shade_structure: 0x00aa00,
      extra_item: 0xffcc00,
      shed_part: 0x888888,
    };

    // Three.js objects
    this.scene = null;
    this.camera = null;
    this.renderer = null;
    this.controls = null;
    this.trailerGroup = null;
    this.itemsGroup = null;

    this.init();
  }

  init() {
    this.setupScene();
    this.setupCamera();
    this.setupRenderer();
    this.setupLighting();
    this.createTrailer();
    this.createItems();
    this.setupControls();
    this.setupEventListeners();
    this.animate();
  }

  setupScene() {
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xf0f0f0);
    this.trailerGroup = new THREE.Group();
    this.itemsGroup = new THREE.Group();
    this.scene.add(this.trailerGroup);
    this.scene.add(this.itemsGroup);
  }

  setupCamera() {
    const width = this.container.clientWidth;
    const height = this.container.clientHeight;
    this.camera = new THREE.PerspectiveCamera(75, width / height, 0.1, 1000);

    // Position camera to view trailer from an angled perspective
    // Show both decks clearly
    const trailerLength = this.trailerSpecs.totalLength;
    const trailerWidth = this.trailerSpecs.trailerWidth;
    const trailerHeight = this.trailerSpecs.topDeckHeight;

    this.camera.position.set(
      trailerLength / 2, // centered on length
      trailerHeight * 2, // above the trailer
      trailerWidth * 2.5 // back/right to see it in perspective
    );
    this.camera.lookAt(trailerLength / 2, trailerHeight / 2, 0);
  }

  setupRenderer() {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setSize(
      this.container.clientWidth,
      this.container.clientHeight
    );
    this.renderer.setPixelRatio(window.devicePixelRatio);
    this.renderer.shadowMap.enabled = true;
    this.container.appendChild(this.renderer.domElement);
  }

  setupLighting() {
    // Ambient light
    const ambientLight = new THREE.AmbientLight(0xffffff, 0.6);
    this.scene.add(ambientLight);

    // Directional light (sun)
    const directionalLight = new THREE.DirectionalLight(0xffffff, 0.8);
    directionalLight.position.set(
      this.trailerSpecs.totalLength / 2,
      this.trailerSpecs.topDeckHeight * 3,
      this.trailerSpecs.trailerWidth * 2
    );
    directionalLight.castShadow = true;
    directionalLight.shadow.mapSize.width = 2048;
    directionalLight.shadow.mapSize.height = 2048;
    this.scene.add(directionalLight);

    // Ground plane for shadows
    const groundGeometry = new THREE.PlaneGeometry(100, 100);
    const groundMaterial = new THREE.ShadowMaterial({ opacity: 0.3 });
    const ground = new THREE.Mesh(groundGeometry, groundMaterial);
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.1;
    ground.receiveShadow = true;
    this.scene.add(ground);
  }

  createTrailer() {
    const specs = this.trailerSpecs;

    // Lower deck
    this.createDeck(
      specs.lowerDeckLength,
      specs.trailerWidth,
      0, // x position
      specs.lowerDeckHeight,
      0x444444
    );

    // Top deck (offset by lower deck length)
    this.createDeck(
      specs.topDeckLength,
      specs.trailerWidth,
      specs.lowerDeckLength, // x position (after lower deck)
      specs.topDeckHeight,
      0x555555
    );

    // Step edge visualization
    this.createStepEdge();

    // Trailer frame outlines
    this.createFrameOutlines();
  }

  createDeck(length, width, xOffset, height, color) {
    const geometry = new THREE.BoxGeometry(length, 0.2, width);
    const material = new THREE.MeshStandardMaterial({
      color,
      metalness: 0.3,
      roughness: 0.6,
    });
    const deck = new THREE.Mesh(geometry, material);
    deck.position.set(xOffset + length / 2, height, 0);
    deck.receiveShadow = true;
    deck.castShadow = true;
    deck.userData.isDeck = true;
    this.trailerGroup.add(deck);

    // Add reflective striping (visual indicator)
    this.addStriping(deck, xOffset, height, length, width);
  }

  addStriping(deck, xOffset, height, length, width) {
    // Simple lines to indicate reflective striping
    const lineMaterial = new THREE.LineBasicMaterial({
      color: 0xff0000,
      linewidth: 2,
    });

    // Red/white stripes at regular intervals
    for (let i = 0; i < length; i += 1) {
      if (i % 2 === 0) {
        const points = [
          new THREE.Vector3(xOffset + i, height + 0.1, -width / 2),
          new THREE.Vector3(xOffset + i, height + 0.1, width / 2),
        ];
        const lineGeometry = new THREE.BufferGeometry().setFromPoints(points);
        const line = new THREE.Line(lineGeometry, lineMaterial);
        this.trailerGroup.add(line);
      }
    }
  }

  createStepEdge() {
    // Visual representation of the step between decks
    const specs = this.trailerSpecs;
    const stepX = specs.stepLocation;
    const lowerHeight = specs.lowerDeckHeight;
    const topHeight = specs.topDeckHeight;
    const heightDiff = topHeight - lowerHeight;

    // Vertical edge between decks
    const edgeGeometry = new THREE.BoxGeometry(0.1, heightDiff, specs.trailerWidth);
    const edgeMaterial = new THREE.MeshStandardMaterial({
      color: 0x333333,
      metalness: 0.4,
      roughness: 0.5,
    });
    const edge = new THREE.Mesh(edgeGeometry, edgeMaterial);
    edge.position.set(
      stepX,
      lowerHeight + heightDiff / 2,
      0
    );
    edge.castShadow = true;
    this.trailerGroup.add(edge);

    // Edge line highlighting (like reflectors)
    const linePoints = [
      new THREE.Vector3(stepX, lowerHeight, -specs.trailerWidth / 2),
      new THREE.Vector3(stepX, topHeight, -specs.trailerWidth / 2),
      new THREE.Vector3(stepX, topHeight, specs.trailerWidth / 2),
      new THREE.Vector3(stepX, lowerHeight, specs.trailerWidth / 2),
      new THREE.Vector3(stepX, lowerHeight, -specs.trailerWidth / 2),
    ];
    const lineMaterial = new THREE.LineBasicMaterial({
      color: 0xff3333,
      linewidth: 2,
    });
    const lineGeometry = new THREE.BufferGeometry().setFromPoints(linePoints);
    const lines = new THREE.Line(lineGeometry, lineMaterial);
    this.trailerGroup.add(lines);
  }

  createFrameOutlines() {
    const specs = this.trailerSpecs;
    const lineMaterial = new THREE.LineBasicMaterial({
      color: 0x666666,
      linewidth: 1,
    });

    // Lower deck corners
    const lowerCorners = [
      new THREE.Vector3(0, specs.lowerDeckHeight, -specs.trailerWidth / 2),
      new THREE.Vector3(specs.lowerDeckLength, specs.lowerDeckHeight, -specs.trailerWidth / 2),
      new THREE.Vector3(specs.lowerDeckLength, specs.lowerDeckHeight, specs.trailerWidth / 2),
      new THREE.Vector3(0, specs.lowerDeckHeight, specs.trailerWidth / 2),
      new THREE.Vector3(0, specs.lowerDeckHeight, -specs.trailerWidth / 2),
    ];
    const lowerGeometry = new THREE.BufferGeometry().setFromPoints(lowerCorners);
    this.trailerGroup.add(new THREE.Line(lowerGeometry, lineMaterial));

    // Top deck corners
    const topCorners = [
      new THREE.Vector3(specs.lowerDeckLength, specs.topDeckHeight, -specs.trailerWidth / 2),
      new THREE.Vector3(specs.totalLength, specs.topDeckHeight, -specs.trailerWidth / 2),
      new THREE.Vector3(specs.totalLength, specs.topDeckHeight, specs.trailerWidth / 2),
      new THREE.Vector3(specs.lowerDeckLength, specs.topDeckHeight, specs.trailerWidth / 2),
      new THREE.Vector3(specs.lowerDeckLength, specs.topDeckHeight, -specs.trailerWidth / 2),
    ];
    const topGeometry = new THREE.BufferGeometry().setFromPoints(topCorners);
    this.trailerGroup.add(new THREE.Line(topGeometry, lineMaterial));
  }

  createItems() {
    this.itemsGroup.clear();

    if (!this.items || this.items.length === 0) {
      return;
    }

    // Group items by deck
    const lowerDeckItems = this.items.filter((item) => item.deck === "lower");
    const topDeckItems = this.items.filter((item) => item.deck === "top");

    // Render items on each deck
    this.renderDeckItems(lowerDeckItems, "lower");
    this.renderDeckItems(topDeckItems, "top");
  }

  renderDeckItems(deckItems, deckType) {
    const specs = this.trailerSpecs;
    const baseHeight =
      deckType === "lower"
        ? specs.lowerDeckHeight
        : specs.topDeckHeight;
    const deckStart =
      deckType === "lower" ? 0 : specs.lowerDeckLength;
    const deckLength =
      deckType === "lower"
        ? specs.lowerDeckLength
        : specs.topDeckLength;
    const maxHeight = deckType === "lower"
      ? specs.maxHeightLowerDeck
      : specs.maxHeightTopDeck;

    let currentX = deckStart;

    deckItems.forEach((item) => {
      const length = item.length || 1;
      const width = specs.trailerWidth * 0.9; // Slightly narrower than trailer
      const height = (item.height || 6) / 12; // Convert feet to scene units

      // Check if item height exceeds allowed height
      const exceedsHeight = (item.height || 0) > maxHeight;

      // Create item box
      const geometry = new THREE.BoxGeometry(length, height, width);
      let color = this.itemColors[item.type] || 0x0066cc;

      // Use red/orange for items exceeding height limits
      if (exceedsHeight) {
        color = 0xff6600; // Orange warning color
      }

      const material = new THREE.MeshStandardMaterial({
        color,
        metalness: 0.1,
        roughness: 0.7,
        transparent: true,
        opacity: exceedsHeight ? 0.6 : 0.85, // More transparent if problem
      });
      const mesh = new THREE.Mesh(geometry, material);

      // Position item
      mesh.position.set(
        currentX + length / 2,
        baseHeight + height / 2,
        0
      );
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.userData = {
        itemId: item.id,
        itemType: item.type,
        serial: item.serial,
        styleAndSize: item.styleAndSize,
        height: item.height,
        exceedsHeight: exceedsHeight,
      };

      // Add enhanced label with serial, style, and size
      this.addItemLabel(
        mesh,
        item.serial,
        item.styleAndSize,
        item.height,
        exceedsHeight,
        needsClamps,
        hasNEDEaves
      );

      // Render clamp indicator if needed
      if (needsClamps) {
        this.renderClampIndicator(currentX, baseHeight, width);
      }

      // Render NED eaves if present
      if (hasNEDEaves) {
        const nedEavesPerSide = (nedEavesInches) / 12;
        this.renderNEDEaves(currentX + length / 2, baseHeight, height, nedEavesPerSide);
      }

      this.itemsGroup.add(mesh);

      // Calculate spacing for next item
      let nextSpacing = length + marginFt;
      if (needsClamps) {
        nextSpacing += clampLengthFt;
      }
      if (hasNEDEaves) {
        nextSpacing += (nedEavesInches * 2) / 12;
      }

      currentX += nextSpacing;
    });
  }

  renderClampIndicator(x, baseHeight, width) {
    // Render a small visual indicator for clamps
    const clampHeight = 0.3; // feet
    const clampLength = (this.constraints.clampLengthInches || 6) / 12; // Convert to feet

    const geometry = new THREE.BoxGeometry(clampLength, clampHeight, width * 0.5);
    const material = new THREE.MeshStandardMaterial({
      color: 0xff9900, // Orange
      metalness: 0.6,
      roughness: 0.3,
    });
    const clamp = new THREE.Mesh(geometry, material);
    clamp.position.set(x + clampLength / 2, baseHeight + clampHeight / 2, 0);
    clamp.userData = { isConstraint: true, type: 'clamp' };
    this.itemsGroup.add(clamp);
  }

  renderNEDEaves(itemX, baseHeight, itemHeight, eavesPerSide) {
    // Render NED eaves extending on each side
    const eavesHeight = itemHeight * 0.3; // Visual representation
    const eavesDepth = 0.2; // Thin visual strip

    // Left eave
    const leftGeometry = new THREE.BoxGeometry(eavesPerSide, eavesHeight, eavesDepth);
    const eaveMaterial = new THREE.MeshStandardMaterial({
      color: 0x996633, // Brown
      metalness: 0.2,
      roughness: 0.6,
    });

    const leftEave = new THREE.Mesh(leftGeometry, eaveMaterial);
    leftEave.position.set(
      itemX - eavesPerSide / 2,
      baseHeight + itemHeight / 2,
      0
    );
    leftEave.userData = { isConstraint: true, type: 'ned_eaves' };
    this.itemsGroup.add(leftEave);

    // Right eave
    const rightEave = new THREE.Mesh(leftGeometry, eaveMaterial);
    rightEave.position.set(
      itemX + eavesPerSide / 2,
      baseHeight + itemHeight / 2,
      0
    );
    rightEave.userData = { isConstraint: true, type: 'ned_eaves' };
    this.itemsGroup.add(rightEave);
  }

  addItemLabel(mesh, serial, styleAndSize = "", height = 0, exceedsHeight = false, needsClamps = false, hasNEDEaves = false) {
    // Create a canvas texture with multi-line label
    const canvas = document.createElement("canvas");
    canvas.width = 512;
    canvas.height = 160;
    const ctx = canvas.getContext("2d");

    // Background
    ctx.fillStyle = exceedsHeight ? "rgba(255, 102, 0, 0.8)" : "rgba(0, 0, 0, 0.6)";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    // Text
    ctx.fillStyle = "white";
    ctx.font = "Bold 28px Arial";
    ctx.textAlign = "center";
    ctx.fillText(serial, 256, 40);

    // Style and size (smaller font)
    ctx.font = "16px Arial";
    if (styleAndSize) {
      ctx.fillText(styleAndSize, 256, 65);
    }

    // Height info (smallest font)
    ctx.font = "14px Arial";
    if (height > 0) {
      const heightText = `H: ${height.toFixed(1)} ft`;
      ctx.fillStyle = exceedsHeight ? "#ffff00" : "lightblue";
      ctx.fillText(heightText, 256, 90);

      // Add warning if exceeds height
      if (exceedsHeight) {
        ctx.fillStyle = "#ffff00";
        ctx.font = "Bold 14px Arial";
        ctx.fillText("⚠ HEIGHT", 256, 112);
      }
    }

    const texture = new THREE.CanvasTexture(canvas);
    const spriteMaterial = new THREE.SpriteMaterial({ map: texture });
    const sprite = new THREE.Sprite(spriteMaterial);
    sprite.scale.set(3, 1, 1);
    sprite.position.copy(mesh.position);
    sprite.position.y += 5; // Above the item

    this.itemsGroup.add(sprite);
  }

  setupControls() {
    if (typeof THREE.OrbitControls === "undefined") {
      console.warn("OrbitControls not loaded");
      return;
    }

    this.controls = new THREE.OrbitControls(
      this.camera,
      this.renderer.domElement
    );
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.05;
    this.controls.autoRotate = false;
    this.controls.autoRotateSpeed = 2;

    // Set reasonable zoom limits
    this.controls.minDistance = 10;
    this.controls.maxDistance = 100;
  }

  setupEventListeners() {
    // Handle window resize
    window.addEventListener("resize", () => this.onWindowResize());

    // Listen for item updates via HTMX
    document.body.addEventListener("htmx:afterSettle", (event) => {
      if (
        event.detail.target &&
        event.detail.target.id === "deck-panels"
      ) {
        // Reload items data and re-render
        this.updateFromDom();
      }
    });
  }

  updateFromDom() {
    // Extract item data from the current DOM state
    this.items = this.extractItemsFromDom();
    this.createItems();
  }

  extractItemsFromDom() {
    const items = [];

    // Helper to extract items from a deck list
    const extractDeckItems = (deckSelector, deckType) => {
      const deckElement = document.querySelector(deckSelector);
      if (!deckElement) return;

      deckElement.querySelectorAll("[data-shed-id]").forEach((el) => {
        // Skip contained items (they have ps-5 padding class indicating nesting)
        if (el.classList.contains("ps-5")) return;

        const shedId = el.dataset.shedId;
        const textContent = el.textContent;
        const serial = textContent.split("—")[0].trim();

        // Extract length from parentheses
        const lengthMatch = textContent.match(/\([\d.]+\s*(?:ft|ft \(kit\))/);
        const length = lengthMatch
          ? parseFloat(lengthMatch[0].match(/[\d.]+/)[0])
          : 10;

        // Determine item type from badges
        let type = "shed";
        if (textContent.includes("Shade Structure")) type = "shade_structure";
        else if (textContent.includes("Extra Load Item")) type = "extra_item";
        else if (textContent.includes("Shed Part")) type = "shed_part";

        items.push({
          id: shedId,
          serial,
          length,
          type,
          deck: deckType,
        });
      });
    };

    extractDeckItems("#top-deck", "top");
    extractDeckItems("#lower-deck", "lower");

    return items;
  }

  toggleTransparency() {
    this.itemsGroup.children.forEach((mesh) => {
      if (mesh.material && mesh.material.opacity !== undefined) {
        mesh.material.opacity =
          mesh.material.opacity > 0.5 ? 0.3 : 0.85;
      }
    });
  }

  resetCamera() {
    const trailerLength = this.trailerSpecs.totalLength;
    const trailerWidth = this.trailerSpecs.trailerWidth;
    const trailerHeight = this.trailerSpecs.topDeckHeight;

    this.camera.position.set(
      trailerLength / 2,
      trailerHeight * 2,
      trailerWidth * 2.5
    );
    this.camera.lookAt(trailerLength / 2, trailerHeight / 2, 0);

    if (this.controls) {
      this.controls.target.set(trailerLength / 2, trailerHeight / 2, 0);
      this.controls.update();
    }
  }

  animate = () => {
    requestAnimationFrame(this.animate);

    if (this.controls) {
      this.controls.update();
    }

    this.renderer.render(this.scene, this.camera);
  };

  onWindowResize = () => {
    const width = this.container.clientWidth;
    const height = this.container.clientHeight;

    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
  };

  // Public method to update items
  updateItems(newItems) {
    this.items = newItems;
    this.createItems();
  }

  // Destroy the visualization (cleanup)
  destroy() {
    if (this.renderer) {
      this.container.removeChild(this.renderer.domElement);
      this.renderer.dispose();
    }
    if (this.controls) {
      this.controls.dispose();
    }
  }
}

// Global instance for page management
let trailerViz = null;

// Initialize on page load
document.addEventListener("DOMContentLoaded", () => {
  const container = document.getElementById("trailer-3d-viewer");
  if (!container) return;

  const dataElement = document.getElementById("trailer-data");
  if (!dataElement) return;

  try {
    const data = JSON.parse(dataElement.textContent);
    trailerViz = new TrailerVisualization("trailer-3d-viewer", data);

    // Setup control buttons
    const transparencyBtn = document.getElementById("toggle-transparency-btn");
    if (transparencyBtn) {
      transparencyBtn.addEventListener("click", () => {
        trailerViz.toggleTransparency();
      });
    }

    const resetBtn = document.getElementById("reset-camera-btn");
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        trailerViz.resetCamera();
      });
    }
  } catch (error) {
    console.error("Failed to initialize trailer visualization:", error);
  }
});
