const controls = document.querySelector(".filters");
const buttons = controls.querySelectorAll("button");
const groups = document.querySelectorAll("#progress [data-group]");
const feedback = document.querySelector("#filter-status");

controls.hidden = false;
for (const button of buttons) {
  button.addEventListener("click", () => {
    const selected = button.dataset.filter;
    for (const group of groups) {
      group.hidden = selected !== "all" && group.dataset.group !== selected;
    }
    for (const option of buttons) {
      option.setAttribute("aria-pressed", String(option === button));
    }
    feedback.textContent = selected === "all" ? "已显示全部研究进展。" : "正在显示" + button.textContent + "项目。";
  });
}
