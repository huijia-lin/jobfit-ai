import "./styles.css";

const button = document.querySelector<HTMLButtonElement>("#allow-microphone")!;
const status = document.querySelector<HTMLParagraphElement>("#microphone-status")!;

button.addEventListener("click", async () => {
  button.disabled = true;
  status.textContent = "Requesting microphone access…";
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
    stream.getTracks().forEach((track) => track.stop());
    status.textContent = "Microphone access granted. Close this tab and choose Record answer in JobFit AI.";
  } catch (failure) {
    button.disabled = false;
    status.textContent = failure instanceof DOMException && failure.name === "NotAllowedError"
      ? "Microphone access was declined. Allow it in Chrome site settings, then try again."
      : "Could not access a microphone. Check that one is connected and available.";
  }
});
