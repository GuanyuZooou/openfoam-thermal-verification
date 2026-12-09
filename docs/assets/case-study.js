const localeLink = document.querySelector("[data-locale]");
const sections = [...document.querySelectorAll("[data-section]")];
const header = document.querySelector(".site-header");

localeLink.addEventListener("click", () => {
  const headerBottom = header.getBoundingClientRect().bottom;
  const selected = document.getElementById(location.hash.slice(1));
  const selectedBox = selected?.getBoundingClientRect();
  const selectedIsVisible = selectedBox && selectedBox.bottom > headerBottom
    && selectedBox.top < window.innerHeight * 0.75;
  const current = selectedIsVisible
    ? selected
    : sections.findLast(section => section.getBoundingClientRect().top <= headerBottom + 32);

  const destination = new URL(localeLink.getAttribute("href"), location.href);
  destination.hash = current?.id ?? "";
  localeLink.href = destination.href;
});

for (const plot of document.querySelectorAll(".plot")) {
  const imageLink = plot.querySelector(".plot-image");
  const image = imageLink.querySelector("img");
  const fallback = plot.querySelector(".plot-fallback");
  const showFallback = () => {
    imageLink.hidden = true;
    fallback.hidden = false;
  };

  image.addEventListener("error", showFallback);
  if (image.complete && image.naturalWidth === 0) showFallback();
}
