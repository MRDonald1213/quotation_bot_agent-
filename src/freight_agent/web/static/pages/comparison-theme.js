// Set the comparison palette before styles are applied on direct visits.
if (/^#\/comparison(?:[/?]|$)/.test(location.hash)) {
  document.documentElement.dataset.theme = "freight-light";
}
