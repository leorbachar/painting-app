const root = document.querySelector("#painting-app");

if (root) {
  const backgroundCanvas = document.querySelector("#background-canvas");
  const paintCanvas = document.querySelector("#paint-canvas");
  const lineArtCanvas = document.querySelector("#line-art-canvas");
  const canvasStage = document.querySelector("#canvas-stage");
  const loading = document.querySelector("#canvas-loading");
  const status = document.querySelector("#paint-status");
  const undoButton = document.querySelector("#undo-button");
  const redoButton = document.querySelector("#redo-button");
  const clearButton = document.querySelector("#clear-button");
  const zoomInButton = document.querySelector("#zoom-in-button");
  const zoomOutButton = document.querySelector("#zoom-out-button");
  const resetViewButton = document.querySelector("#reset-view-button");
  const zoomLevel = document.querySelector("#zoom-level");
  const saveStatus = document.querySelector("#save-status");
  const sizePicker = document.querySelector(".size-picker");
  const brushModePicker = document.querySelector(".brush-mode-picker");
  const colorButtons = [...document.querySelectorAll(".color-choice")];
  const toolButtons = [...document.querySelectorAll(".tool-choice")];
  const sizeButtons = [...document.querySelectorAll(".size-choice")];
  const brushModeButtons = [...document.querySelectorAll(".brush-mode-choice")];

  const width = paintCanvas.width;
  const height = paintCanvas.height;
  const paintContext = paintCanvas.getContext("2d");
  const regionCanvas = document.createElement("canvas");
  regionCanvas.width = width;
  regionCanvas.height = height;
  const regionContext = regionCanvas.getContext("2d", { willReadFrequently: true });
  const fillCanvas = document.createElement("canvas");
  fillCanvas.width = width;
  fillCanvas.height = height;
  const fillContext = fillCanvas.getContext("2d");
  const strokeCanvas = document.createElement("canvas");
  strokeCanvas.width = width;
  strokeCanvas.height = height;
  const strokeContext = strokeCanvas.getContext("2d");
  const maskCanvas = document.createElement("canvas");
  maskCanvas.width = width;
  maskCanvas.height = height;
  const maskContext = maskCanvas.getContext("2d");
  const regionMaskCache = new Map();

  let regionPixels = null;
  let selectedColor = colorButtons[0]?.dataset.color ?? "#ef476f";
  let activeTool = "fill";
  let activeSize = "medium";
  let brushMode = "bounded";
  let activePointer = null;
  let activeStroke = null;
  let panStart = null;
  let zoom = 1;
  let panX = 0;
  let panY = 0;
  let projectId = root.dataset.projectId;
  let projectRevision = 0;
  let saveTimer = null;
  let saveInFlight = false;
  let savePending = false;
  let changeCounter = 0;
  let lastSavedChangeCounter = 0;
  const undoStack = [];
  const redoStack = [];

  root.dataset.activeTool = activeTool;

  const loadImage = (url) =>
    new Promise((resolve, reject) => {
      const image = new Image();
      image.decoding = "async";
      image.onload = () => resolve(image);
      image.onerror = () => reject(new Error(`Could not load ${url}`));
      image.src = url;
    });

  const initialize = async () => {
    try {
      const [background, lineArt, regionMap] = await Promise.all([
        loadImage(root.dataset.backgroundUrl),
        loadImage(root.dataset.lineArtUrl),
        loadImage(root.dataset.regionMapUrl),
      ]);
      backgroundCanvas.getContext("2d").drawImage(background, 0, 0, width, height);
      lineArtCanvas.getContext("2d").drawImage(lineArt, 0, 0, width, height);
      regionContext.drawImage(regionMap, 0, 0, width, height);
      regionPixels = regionContext.getImageData(0, 0, width, height).data;
      await restoreProject();
      updateControls(renderPaint());
      updateView();
      if (changeCounter > lastSavedChangeCounter && window.navigator.onLine) {
        saveTimer = window.setTimeout(persistProject, 1200);
      }
      loading.hidden = true;
    } catch (error) {
      loading.textContent = root.dataset.loadError;
      loading.classList.add("canvas-loading--error");
    }
  };

  const decodeRegionId = (pixelIndex) =>
    regionPixels[pixelIndex] | (regionPixels[pixelIndex + 1] << 8);

  const canvasPoint = (event) => {
    const bounds = paintCanvas.getBoundingClientRect();
    return {
      x: Math.min(
        width - 1,
        Math.max(0, ((event.clientX - bounds.left) * width) / bounds.width),
      ),
      y: Math.min(
        height - 1,
        Math.max(0, ((event.clientY - bounds.top) * height) / bounds.height),
      ),
    };
  };

  const parseColor = (hexColor) => [
    Number.parseInt(hexColor.slice(1, 3), 16),
    Number.parseInt(hexColor.slice(3, 5), 16),
    Number.parseInt(hexColor.slice(5, 7), 16),
  ];

  const brushWidth = (size) => {
    const ratios = { small: 0.0125, medium: 0.025, large: 0.05 };
    return Math.max(2, Math.min(width, height) * ratios[size]);
  };

  const drawFill = (regionId, color) => {
    const output = fillContext.createImageData(width, height);
    const [red, green, blue] = parseColor(color);
    for (let pixel = 0; pixel < regionPixels.length; pixel += 4) {
      if (decodeRegionId(pixel) !== regionId) continue;
      output.data[pixel] = red;
      output.data[pixel + 1] = green;
      output.data[pixel + 2] = blue;
      output.data[pixel + 3] = 255;
    }
    fillContext.clearRect(0, 0, width, height);
    fillContext.putImageData(output, 0, 0);
    paintContext.drawImage(fillCanvas, 0, 0);
  };

  const drawStroke = (command) => {
    const points = command.points;
    if (points.length === 0) return;
    strokeContext.clearRect(0, 0, width, height);
    strokeContext.save();
    strokeContext.globalCompositeOperation = "source-over";
    strokeContext.strokeStyle = command.color ?? "#000000";
    strokeContext.fillStyle = command.color ?? "#000000";
    strokeContext.lineWidth = command.width;
    strokeContext.lineCap = "round";
    strokeContext.lineJoin = "round";
    if (points.length === 1) {
      strokeContext.beginPath();
      strokeContext.arc(
        points[0].x,
        points[0].y,
        command.width / 2,
        0,
        Math.PI * 2,
      );
      strokeContext.fill();
    } else {
      strokeContext.beginPath();
      strokeContext.moveTo(points[0].x, points[0].y);
      for (const point of points.slice(1)) {
        strokeContext.lineTo(point.x, point.y);
      }
      strokeContext.stroke();
    }
    if (command.clipRegionId !== undefined) {
      strokeContext.globalCompositeOperation = "destination-in";
      strokeContext.drawImage(regionMask(command.clipRegionId), 0, 0);
    }
    strokeContext.restore();
    paintContext.save();
    paintContext.globalCompositeOperation =
      command.type === "erase" ? "destination-out" : "source-over";
    paintContext.drawImage(strokeCanvas, 0, 0);
    paintContext.restore();
  };

  const regionMask = (regionId) => {
    if (regionMaskCache.has(regionId)) return regionMaskCache.get(regionId);
    const output = maskContext.createImageData(width, height);
    for (let pixel = 0; pixel < regionPixels.length; pixel += 4) {
      if (decodeRegionId(pixel) !== regionId) continue;
      output.data[pixel] = 255;
      output.data[pixel + 1] = 255;
      output.data[pixel + 2] = 255;
      output.data[pixel + 3] = 255;
    }
    maskContext.clearRect(0, 0, width, height);
    maskContext.putImageData(output, 0, 0);
    const cachedMask = document.createElement("canvas");
    cachedMask.width = width;
    cachedMask.height = height;
    cachedMask.getContext("2d").drawImage(maskCanvas, 0, 0);
    regionMaskCache.set(regionId, cachedMask);
    return cachedMask;
  };

  const renderPaint = () => {
    paintContext.clearRect(0, 0, width, height);
    let hasContent = false;
    for (const command of undoStack) {
      if (command.type === "clear") {
        paintContext.clearRect(0, 0, width, height);
        hasContent = false;
      } else if (command.type === "fill") {
        drawFill(command.regionId, command.color);
        hasContent = true;
      } else {
        drawStroke(command);
        if (command.type === "stroke") hasContent = true;
      }
    }
    return hasContent;
  };

  const updateControls = (hasContent = null) => {
    const visibleContent = hasContent ?? renderPaint();
    undoButton.disabled = undoStack.length === 0;
    redoButton.disabled = redoStack.length === 0;
    clearButton.disabled = !visibleContent;
  };

  const commitCommand = (command, message) => {
    undoStack.push(command);
    redoStack.length = 0;
    const hasContent = renderPaint();
    updateControls(hasContent);
    announce(message);
    schedulePersistence();
  };

  const announce = (message) => {
    status.textContent = "";
    window.requestAnimationFrame(() => {
      status.textContent = message;
    });
  };

  const currentRegionColor = (regionId) => {
    for (let index = undoStack.length - 1; index >= 0; index -= 1) {
      const command = undoStack[index];
      if (command.type === "clear") return null;
      if (command.type === "erase") return null;
      if (command.type === "fill" && command.regionId === regionId) {
        return command.color;
      }
    }
    return null;
  };

  const fillAt = (event) => {
    if (!regionPixels) return;
    const point = canvasPoint(event);
    const x = Math.floor(point.x);
    const y = Math.floor(point.y);
    const regionId = decodeRegionId((y * width + x) * 4);
    if (regionId === 0 || currentRegionColor(regionId) === selectedColor) return;
    commitCommand(
      { type: "fill", regionId, color: selectedColor },
      root.dataset.filledMessage,
    );
  };

  const updateView = () => {
    canvasStage.style.transform = `translate(${panX}px, ${panY}px) scale(${zoom})`;
    zoomLevel.value = `${Math.round(zoom * 100)}%`;
    zoomOutButton.disabled = zoom <= 1;
    zoomInButton.disabled = zoom >= 4;
    resetViewButton.disabled = zoom === 1 && panX === 0 && panY === 0;
  };

  const projectDocument = () => ({
    schema_version: 1,
    sketch_version_id: root.dataset.sketchVersionId,
    commands: undoStack.map((command) => structuredClone(command)),
    viewport: { zoom, panX, panY },
  });

  const recoveryKey = () =>
    `painting-recovery:${root.dataset.sketchVersionId}:${projectId || "new"}`;

  const readRecovery = () => {
    try {
      const raw = window.localStorage.getItem(recoveryKey());
      if (!raw) return null;
      const recovery = JSON.parse(raw);
      if (
        recovery?.document?.sketch_version_id !== root.dataset.sketchVersionId ||
        !Array.isArray(recovery.document.commands)
      ) {
        return null;
      }
      return recovery;
    } catch (error) {
      return null;
    }
  };

  const writeRecovery = () => {
    try {
      window.localStorage.setItem(
        recoveryKey(),
        JSON.stringify({
          revision: projectRevision,
          document: projectDocument(),
        }),
      );
    } catch (error) {
      // Server autosave remains available when browser storage is unavailable.
    }
  };

  const removeRecovery = (key = recoveryKey()) => {
    try {
      window.localStorage.removeItem(key);
    } catch (error) {
      // Nothing else is required when browser storage is unavailable.
    }
  };

  const applyDocument = (document) => {
    undoStack.length = 0;
    redoStack.length = 0;
    undoStack.push(...document.commands);
    zoom = document.viewport?.zoom ?? 1;
    panX = document.viewport?.panX ?? 0;
    panY = document.viewport?.panY ?? 0;
  };

  const restoreProject = async () => {
    if (!projectId) {
      const recovery = readRecovery();
      if (recovery) {
        applyDocument(recovery.document);
        changeCounter = 1;
      }
      return;
    }
    try {
      const response = await fetch(
        `${root.dataset.projectsUrl}/${encodeURIComponent(projectId)}`,
        { headers: { Accept: "application/json" } },
      );
      if (!response.ok) throw new Error("Project could not be loaded");
      const project = await response.json();
      projectRevision = project.revision;
      const recovery = readRecovery();
      if (recovery && recovery.revision === projectRevision) {
        applyDocument(recovery.document);
        changeCounter = 1;
      } else {
        applyDocument(project.document);
      }
      saveStatus.textContent = root.dataset.savedMessage;
    } catch (error) {
      const recovery = readRecovery();
      if (recovery) applyDocument(recovery.document);
      saveStatus.textContent = root.dataset.saveErrorMessage;
    }
  };

  const schedulePersistence = () => {
    changeCounter += 1;
    writeRecovery();
    window.clearTimeout(saveTimer);
    saveTimer = window.setTimeout(persistProject, 1200);
  };

  const persistProject = async () => {
    if (saveInFlight) {
      savePending = true;
      return;
    }
    saveInFlight = true;
    const savedChangeCounter = changeCounter;
    const document = projectDocument();
    saveStatus.textContent = root.dataset.savingMessage;
    try {
      const creating = !projectId;
      const endpoint = creating
        ? root.dataset.projectsUrl
        : `${root.dataset.projectsUrl}/${encodeURIComponent(projectId)}`;
      const body = creating
        ? { sketch_slug: root.dataset.sketchSlug, document }
        : { expected_revision: projectRevision, document };
      const response = await fetch(endpoint, {
        method: creating ? "POST" : "PUT",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
          "X-CSRF-Token": root.dataset.csrfToken,
        },
        body: JSON.stringify(body),
      });
      if (response.status === 409) {
        saveStatus.textContent = root.dataset.conflictMessage;
        return;
      }
      if (!response.ok) throw new Error("Project could not be saved");
      const project = await response.json();
      const previousRecoveryKey = recoveryKey();
      projectId = project.id;
      projectRevision = project.revision;
      root.dataset.projectId = projectId;
      const url = new URL(window.location.href);
      url.searchParams.set("project", projectId);
      window.history.replaceState({}, "", url);
      uploadThumbnail().catch(() => {
        // The editable project is durable even if its preview cannot be updated.
      });
      removeRecovery(previousRecoveryKey);
      if (changeCounter === savedChangeCounter) {
        lastSavedChangeCounter = savedChangeCounter;
        removeRecovery();
        saveStatus.textContent = root.dataset.savedMessage;
      } else {
        writeRecovery();
        savePending = true;
      }
    } catch (error) {
      writeRecovery();
      saveStatus.textContent = root.dataset.saveErrorMessage;
    } finally {
      saveInFlight = false;
      if (savePending) {
        savePending = false;
        window.clearTimeout(saveTimer);
        saveTimer = window.setTimeout(persistProject, 250);
      }
    }
  };

  const uploadThumbnail = async () => {
    if (!projectId) return;
    const maximumDimension = 320;
    const scale = Math.min(1, maximumDimension / Math.max(width, height));
    const thumbnail = document.createElement("canvas");
    thumbnail.width = Math.max(1, Math.round(width * scale));
    thumbnail.height = Math.max(1, Math.round(height * scale));
    const context = thumbnail.getContext("2d");
    context.drawImage(
      backgroundCanvas,
      0,
      0,
      thumbnail.width,
      thumbnail.height,
    );
    context.drawImage(paintCanvas, 0, 0, thumbnail.width, thumbnail.height);
    context.drawImage(lineArtCanvas, 0, 0, thumbnail.width, thumbnail.height);
    const content = await new Promise((resolve, reject) => {
      thumbnail.toBlob(
        (blob) => (blob ? resolve(blob) : reject(new Error("Thumbnail failed"))),
        "image/png",
      );
    });
    const response = await fetch(
      `${root.dataset.projectsUrl}/${encodeURIComponent(projectId)}/thumbnail`,
      {
        method: "PUT",
        headers: {
          "Content-Type": "image/png",
          "X-CSRF-Token": root.dataset.csrfToken,
        },
        body: content,
      },
    );
    if (!response.ok) throw new Error("Thumbnail upload failed");
  };

  const beginPointerAction = (event) => {
    if (!regionPixels || activePointer !== null) return;
    event.preventDefault();
    activePointer = event.pointerId;
    paintCanvas.setPointerCapture(event.pointerId);
    if (activeTool === "fill") {
      fillAt(event);
      activePointer = null;
      paintCanvas.releasePointerCapture(event.pointerId);
      return;
    }
    if (activeTool === "pan") {
      panStart = {
        clientX: event.clientX,
        clientY: event.clientY,
        panX,
        panY,
      };
      root.dataset.panning = "true";
      return;
    }
    const point = canvasPoint(event);
    activeStroke = {
      type: activeTool === "eraser" ? "erase" : "stroke",
      width: brushWidth(activeSize),
      points: [point],
    };
    if (activeTool === "brush") {
      activeStroke.color = selectedColor;
      if (brushMode === "bounded") {
        const regionId = decodeRegionId(
          (Math.floor(point.y) * width + Math.floor(point.x)) * 4,
        );
        if (regionId === 0) {
          activeStroke = null;
          activePointer = null;
          paintCanvas.releasePointerCapture(event.pointerId);
          return;
        }
        activeStroke.clipRegionId = regionId;
      }
    }
  };

  const continuePointerAction = (event) => {
    if (event.pointerId !== activePointer) return;
    event.preventDefault();
    if (activeTool === "pan" && panStart) {
      panX = panStart.panX + event.clientX - panStart.clientX;
      panY = panStart.panY + event.clientY - panStart.clientY;
      updateView();
      return;
    }
    if (!activeStroke) return;
    const events = event.getCoalescedEvents?.() ?? [event];
    activeStroke.points.push(...events.map(canvasPoint));
    renderPaint();
    drawStroke(activeStroke);
  };

  const endPointerAction = (event) => {
    if (event.pointerId !== activePointer) return;
    event.preventDefault();
    if (paintCanvas.hasPointerCapture(event.pointerId)) {
      paintCanvas.releasePointerCapture(event.pointerId);
    }
    root.dataset.panning = "false";
    const completedPan = panStart !== null;
    panStart = null;
    activePointer = null;
    if (!activeStroke) {
      if (completedPan) schedulePersistence();
      return;
    }
    const command = activeStroke;
    activeStroke = null;
    commitCommand(
      command,
      command.type === "erase"
        ? root.dataset.erasedMessage
        : root.dataset.strokeMessage,
    );
  };

  colorButtons.forEach((button) => {
    button.addEventListener("click", () => {
      selectedColor = button.dataset.color;
      colorButtons.forEach((candidate) => {
        candidate.setAttribute("aria-checked", String(candidate === button));
      });
    });
  });

  toolButtons.forEach((button) => {
    button.addEventListener("click", () => {
      activeTool = button.dataset.tool;
      root.dataset.activeTool = activeTool;
      sizePicker.disabled = !["brush", "eraser"].includes(activeTool);
      brushModePicker.disabled = activeTool !== "brush";
      toolButtons.forEach((candidate) => {
        candidate.setAttribute("aria-pressed", String(candidate === button));
      });
    });
  });

  sizeButtons.forEach((button) => {
    button.addEventListener("click", () => {
      activeSize = button.dataset.size;
      sizeButtons.forEach((candidate) => {
        candidate.setAttribute("aria-pressed", String(candidate === button));
      });
    });
  });

  brushModeButtons.forEach((button) => {
    button.addEventListener("click", () => {
      brushMode = button.dataset.brushMode;
      brushModeButtons.forEach((candidate) => {
        candidate.setAttribute("aria-pressed", String(candidate === button));
      });
    });
  });

  paintCanvas.addEventListener("pointerdown", beginPointerAction);
  paintCanvas.addEventListener("pointermove", continuePointerAction);
  paintCanvas.addEventListener("pointerup", endPointerAction);
  paintCanvas.addEventListener("pointercancel", endPointerAction);

  const undo = () => {
    const command = undoStack.pop();
    if (!command) return;
    redoStack.push(command);
    updateControls(renderPaint());
    schedulePersistence();
  };

  const redo = () => {
    const command = redoStack.pop();
    if (!command) return;
    undoStack.push(command);
    updateControls(renderPaint());
    schedulePersistence();
  };

  undoButton.addEventListener("click", undo);
  redoButton.addEventListener("click", redo);

  window.addEventListener("keydown", (event) => {
    if (!(event.ctrlKey || event.metaKey)) return;
    if (event.target.matches("input, textarea, select")) return;
    const key = event.key.toLowerCase();
    if (key === "z") {
      event.preventDefault();
      if (event.shiftKey) redo();
      else undo();
    } else if (key === "y") {
      event.preventDefault();
      redo();
    }
  });

  clearButton.addEventListener("click", () => {
    if (clearButton.disabled) return;
    if (!window.confirm(root.dataset.clearConfirmation)) return;
    commitCommand({ type: "clear" }, root.dataset.clearedMessage);
  });

  zoomInButton.addEventListener("click", () => {
    zoom = Math.min(4, zoom + 0.25);
    updateView();
    schedulePersistence();
  });

  zoomOutButton.addEventListener("click", () => {
    zoom = Math.max(1, zoom - 0.25);
    if (zoom === 1) {
      panX = 0;
      panY = 0;
    }
    updateView();
    schedulePersistence();
  });

  resetViewButton.addEventListener("click", () => {
    zoom = 1;
    panX = 0;
    panY = 0;
    updateView();
    schedulePersistence();
  });

  window.addEventListener("offline", () => {
    writeRecovery();
    saveStatus.textContent = root.dataset.offlineMessage;
  });

  window.addEventListener("online", () => {
    if (changeCounter > lastSavedChangeCounter) {
      window.clearTimeout(saveTimer);
      saveTimer = window.setTimeout(persistProject, 250);
    }
  });

  updateView();
  initialize();
}
