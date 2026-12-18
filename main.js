// Lightbox for gallery tiles (works with .ph placeholders or real <img> elements)
const lightbox = document.getElementById("lightbox");
const lightboxMedia = document.getElementById("lightbox-media");

if (lightbox && lightboxMedia && typeof lightbox.showModal === "function") {
  document.querySelectorAll(".tile").forEach((tile) => {
    tile.addEventListener("click", () => {
      const media = tile.querySelector(".ph, img");
      if (!media) return;
      lightboxMedia.replaceChildren(media.cloneNode(true));
      lightbox.showModal();
    });
  });

  lightbox.addEventListener("click", (event) => {
    if (event.target === lightbox) lightbox.close();
  });

  const closeButton = lightbox.querySelector(".lightbox-close");
  if (closeButton) {
    closeButton.addEventListener("click", () => lightbox.close());
  }
}
