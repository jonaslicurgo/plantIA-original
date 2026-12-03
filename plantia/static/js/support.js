/* Display ticket notifications without collecting telemetry or sending message text. */
for (const badge of document.querySelectorAll("[data-support-count]")) {
    const refresh = async () => {
        if (document.hidden) return;
        try {
            const response = await fetch(badge.dataset.supportCount, {cache: "no-store"});
            if (!response.ok) return;
            const data = await response.json();
            badge.textContent = data.unread ? `(${data.unread})` : "";
        } catch (_) { /* Offline use preserves the current badge. */ }
    };
    refresh();
    setInterval(refresh, 60000);
}

// The browser translates locally where a supported language pack is available.
for (const button of document.querySelectorAll("[data-translate-message]")) {
    button.addEventListener("click", async () => {
        button.disabled = true;
        const output = button.nextElementSibling;
        try {
            const language = value => value === "zh-Hans" ? "zh" : value.split("-")[0];
            const translator = await Translator.create({
                sourceLanguage: language(button.dataset.source), targetLanguage: language(button.dataset.target),
            });
            try {
                output.textContent = await translator.translate(document.getElementById(button.dataset.translateMessage).textContent);
            } finally {
                translator.destroy();
            }
        } catch (_) {
            output.textContent = button.dataset.unavailable;
        } finally {
            button.disabled = false;
        }
    });
}
