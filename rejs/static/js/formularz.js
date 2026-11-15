// Po błędzie walidacji przenosi fokus na podsumowanie błędów, żeby czytnik
// ekranu od razu je odczytał (W16).
document.addEventListener("DOMContentLoaded", function () {
    var podsumowanie = document.getElementById("error-summary");
    if (podsumowanie) {
        podsumowanie.focus();
    }
});
