"use strict";

async function prepareDiagnosisPhoto(file, messages) {
    const maxSide = 1440;
    const targetBytes = 1900 * 1024;
    const accepted = ["image/jpeg", "image/png", "image/webp"];
    if (file.size > 32 * 1024 * 1024) throw new Error(messages.large);
    if (!accepted.includes(file.type)) throw new Error(messages.invalid);

    let image;
    try {
        image = await createImageBitmap(file, { imageOrientation: "from-image" });
    } catch {
        throw new Error(messages.invalid);
    }

    const canvas = document.createElement("canvas");
    try {
        const longest = Math.max(image.width, image.height);
        const scale = Math.min(1, maxSide / longest);
        canvas.width = Math.max(1, Math.round(image.width * scale));
        canvas.height = Math.max(1, Math.round(image.height * scale));
        const context = canvas.getContext("2d", { alpha: false });
        context.fillStyle = "#fff";
        context.fillRect(0, 0, canvas.width, canvas.height);
        context.drawImage(image, 0, 0, canvas.width, canvas.height);

        for (const quality of [0.88, 0.80, 0.72]) {
            const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", quality));
            if (blob?.type === "image/jpeg" && blob.size <= targetBytes) return blob;
        }
        throw new Error(messages.large);
    } finally {
        image.close();
        canvas.width = canvas.height = 0;
    }
}

const diagnosisForm = document.querySelector("#health-diagnosis");
if (diagnosisForm && typeof createImageBitmap === "function" && HTMLCanvasElement.prototype.toBlob) {
    const gallery = diagnosisForm.elements.photo;
    const cameraLabel = document.querySelector("#health-camera");
    const camera = cameraLabel?.querySelector("input");
    const fileName = document.querySelector("#health-photo-name");
    const error = document.querySelector("#health-diagnosis-error");
    const progress = document.querySelector("#health-diagnosis-progress");
    const submit = diagnosisForm.querySelector('button[type="submit"]');
    const messages = diagnosisForm.dataset;

    if (gallery && camera) {
        gallery.required = false;
        cameraLabel.hidden = false;
        for (const [input, other] of [[gallery, camera], [camera, gallery]]) {
            input.addEventListener("change", () => {
                if (input.files.length) other.value = "";
                fileName.textContent = (gallery.files[0] || camera.files[0])?.name || "";
                error.textContent = "";
            });
        }
    }
    const controls = [submit, gallery, camera].filter(Boolean);

    diagnosisForm.addEventListener("submit", async event => {
        event.preventDefault();
        if (submit.disabled) return;
        error.textContent = "";
        const file = gallery?.files[0] || camera?.files[0];
        if (gallery && !file?.size) {
            error.textContent = messages.missing;
            gallery.focus();
            return;
        }
        const plans = document.getElementById("health-quota-plans");
        plans.hidden = true;
        const body = new FormData(diagnosisForm);
        controls.forEach(control => { control.disabled = true; });
        progress.textContent = messages.progress;
        try {
            if (file) {
                try {
                    body.set("photo", await prepareDiagnosisPhoto(file, messages), "plant.jpg");
                } catch (failure) {
                    error.textContent = [messages.large, messages.invalid].includes(failure.message)
                        ? failure.message : messages.invalid;
                    return;
                }
            } else {
                body.delete("photo");
            }
            const response = await fetch(messages.endpoint, {
                method: "POST", body, headers: { Accept: "application/json" }, redirect: "error"
            });
            if (response.status === 413) {
                error.textContent = messages.large;
                return;
            }
            if (!response.headers.get("content-type")?.includes("application/json")) {
                throw new Error();
            }
            const result = await response.json();
            if (!response.ok) {
                plans.hidden = result.plans_url !== "/assinatura#planos";
                error.textContent = typeof result.detail === "string" ? result.detail : messages.failed;
                return;
            }
            if (!Number.isSafeInteger(result.id) || result.id < 1) throw new Error();
            const historyPath = diagnosisForm.action.replace(/\/avaliar$/, "");
            const reuseQuery = result.reused === true ? "?reused=1" : "";
            window.history.replaceState(null, "", historyPath + reuseQuery + "#event-" + result.id);
            window.location.reload();
        } catch {
            error.textContent = messages.failed;
        } finally {
            controls.forEach(control => { control.disabled = false; });
            progress.textContent = "";
        }
    });
}

if (/^#event-\d+$/.test(window.location.hash)) {
    (document.getElementById("health-reused-notice") || document.getElementById(window.location.hash.slice(1)))?.focus();
}
