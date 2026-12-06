(() => {
  const fileInput = document.querySelector("#post-file-input");
  const dropZone = document.querySelector("#file-drop-zone");
  const filePreview = document.querySelector("#post-preview");
  const linkInput = document.querySelector("#post-link-input");
  const linkPreview = document.querySelector("#link-preview");

  if (!fileInput || !dropZone || !filePreview || !linkInput || !linkPreview) return;

  const labels = {
    pdf: ["PDF", "PDF", "pdf"],
    doc: ["Word", "W", "word"],
    docx: ["Word", "W", "word"],
    xls: ["Excel", "X", "excel"],
    xlsx: ["Excel", "X", "excel"],
    ppt: ["PowerPoint", "P", "powerpoint"],
    pptx: ["PowerPoint", "P", "powerpoint"],
    txt: ["Text file", "TXT", "text"],
    zip: ["ZIP archive", "ZIP", "archive"],
  };
  let previewObjectUrl = null;

  function formatSize(size) {
    if (size < 1024) return `${size} B`;
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
    return `${(size / (1024 * 1024)).toFixed(1)} MB`;
  }

  function attachmentCard(name, size, extension) {
    const [label, icon, badge] = labels[extension] || ["File", "FILE", "generic"];
    const card = document.createElement("div");
    card.className = "file-attachment";
    const iconElement = document.createElement("span");
    iconElement.className = `file-badge badge-${badge}`;
    iconElement.textContent = icon;
    const details = document.createElement("span");
    details.className = "attachment-details";
    const title = document.createElement("strong");
    title.textContent = name;
    const subtitle = document.createElement("small");
    subtitle.textContent = `${label} · ${formatSize(size)}`;
    details.append(title, subtitle);
    card.append(iconElement, details);
    return card;
  }

  function previewFile(file) {
    filePreview.replaceChildren();
    filePreview.hidden = !file;
    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
      previewObjectUrl = null;
    }
    if (!file) {
      document.querySelector("#file-picker-title").textContent = "Choose a file";
      document.querySelector("#file-picker-hint").textContent =
        "Any file type · up to 50 MB · or drop it here";
      return;
    }

    const extension = file.name.includes(".")
      ? file.name.split(".").pop().toLowerCase()
      : "";
    const url = URL.createObjectURL(file);
    previewObjectUrl = url;
    let preview;
    if (file.type.startsWith("image/")) {
      preview = document.createElement("img");
      preview.className = "preview-image";
      preview.alt = `Preview of ${file.name}`;
      preview.src = url;
    } else if (file.type.startsWith("video/")) {
      preview = document.createElement("video");
      preview.className = "preview-video";
      preview.controls = true;
      preview.playsInline = true;
      preview.src = url;
    } else if (file.type.startsWith("audio/")) {
      preview = document.createElement("div");
      preview.className = "audio-card";
      const cover = document.createElement("span");
      cover.className = "audio-cover";
      cover.textContent = "♫";
      const track = document.createElement("span");
      track.className = "audio-track";
      const title = document.createElement("strong");
      title.textContent = file.name;
      const audio = document.createElement("audio");
      audio.controls = true;
      audio.preload = "metadata";
      audio.src = url;
      track.append(title, audio);
      preview.append(cover, track);
    } else {
      preview = attachmentCard(file.name, file.size, extension);
    }

    filePreview.append(preview);
    document.querySelector("#file-picker-title").textContent = file.name;
    document.querySelector("#file-picker-hint").textContent =
      `${formatSize(file.size)} · click to choose another file`;
  }

  function previewLink() {
    linkPreview.replaceChildren();
    const value = linkInput.value.trim();
    linkPreview.hidden = !value;
    if (!value) return;

    let url;
    try {
      url = new URL(/^[a-z][a-z\d+.-]*:\/\//i.test(value) ? value : `https://${value}`);
    } catch {
      linkPreview.hidden = true;
      return;
    }
    if (!["http:", "https:"].includes(url.protocol)) {
      linkPreview.hidden = true;
      return;
    }

    const card = document.createElement("a");
    card.className = "link-preview-card";
    card.href = url.href;
    card.target = "_blank";
    card.rel = "noopener noreferrer";
    const icon = document.createElement("span");
    icon.className = "link-preview-icon";
    icon.textContent = "↗";
    const details = document.createElement("span");
    details.className = "link-preview-details";
    const domain = document.createElement("strong");
    domain.textContent = url.hostname;
    const fullUrl = document.createElement("small");
    fullUrl.textContent = url.href;
    details.append(domain, fullUrl);
    card.append(icon, details);
    linkPreview.append(card);
  }

  fileInput.addEventListener("change", () => previewFile(fileInput.files[0]));
  linkInput.addEventListener("input", previewLink);
  dropZone.addEventListener("dragover", (event) => {
    event.preventDefault();
    dropZone.classList.add("file-dragging");
  });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("file-dragging"));
  dropZone.addEventListener("drop", (event) => {
    event.preventDefault();
    dropZone.classList.remove("file-dragging");
    const [file] = event.dataTransfer.files;
    if (!file) return;
    const transfer = new DataTransfer();
    transfer.items.add(file);
    fileInput.files = transfer.files;
    previewFile(file);
  });
})();
