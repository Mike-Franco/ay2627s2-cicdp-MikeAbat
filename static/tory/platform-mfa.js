(() => {
  const form = document.querySelector("[data-platform-mfa]");
  const button = form.querySelector("[data-platform-confirm]");
  const feedback = form.querySelector("[data-platform-error]");
  const options = JSON.parse(document.getElementById("platform-webauthn-options").textContent);

  button.addEventListener("click", async () => {
    button.disabled = true;
    feedback.hidden = true;
    try {
      const credential = form.dataset.platformMfa === "enroll"
        ? await window.webauthnJSON.create(options)
        : await window.webauthnJSON.get(options);
      form.elements.credential.value = JSON.stringify(credential);
      form.requestSubmit();
    } catch {
      feedback.textContent = "The security key could not be used. Try again or restart sign-in.";
      feedback.hidden = false;
      button.disabled = false;
    }
  });
})();
