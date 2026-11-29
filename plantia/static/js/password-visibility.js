"use strict";

for (const input of document.querySelectorAll("input[type=password][data-password-toggle]")) {
    const wrapper = document.createElement("span");
    wrapper.className = "password-control";
    input.replaceWith(wrapper);
    wrapper.append(input);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "password-toggle";
    button.setAttribute("aria-label", input.dataset.passwordToggle);
    button.setAttribute("aria-pressed", "false");
    button.innerHTML = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6-10-6-10-6Z"/><circle cx="12" cy="12" r="2.5"/><path class="password-slash" d="m3 3 18 18"/></svg>';
    button.addEventListener("click", () => {
        const visible = input.type === "password";
        input.type = visible ? "text" : "password";
        button.setAttribute("aria-pressed", String(visible));
        button.setAttribute("aria-label", visible ? input.dataset.passwordHide : input.dataset.passwordToggle);
    });
    wrapper.append(button);
}
