// Strona zgłoszenia, gdy mail z potwierdzeniem nie wyszedł (W2):
// fokus na komunikacie tuż po wysłaniu formularza i przycisk „Kopiuj link”.
// Bez JS link jest widoczny jako zwykły tekst, a przycisk pozostaje ukryty.
document.addEventListener("DOMContentLoaded", function () {
    var naglowek = document.querySelector("#mail-niewyslany-tytul[data-fokus]");
    if (naglowek) {
        naglowek.focus();
    }

    var przycisk = document.getElementById("kopiuj-link");
    var status = document.getElementById("kopiuj-link-status");
    if (!przycisk || !status) {
        return;
    }
    var link = przycisk.getAttribute("data-link");

    function ogloszenie(tekst) {
        // wyczyszczenie przed wpisaniem, żeby czytnik ogłosił też drugie kliknięcie
        status.textContent = "";
        window.setTimeout(function () { status.textContent = tekst; }, 50);
    }

    function kopiujZapasowo() {
        var pole = document.createElement("textarea");
        pole.value = link;
        pole.setAttribute("readonly", "");
        pole.style.position = "fixed";
        pole.style.opacity = "0";
        document.body.appendChild(pole);
        pole.select();
        var ok = false;
        try {
            ok = document.execCommand("copy");
        } catch (e) {
            ok = false;
        }
        document.body.removeChild(pole);
        przycisk.focus();
        return ok;
    }

    var BLAD = "Nie udało się skopiować. Zaznacz link powyżej i skopiuj go ręcznie.";
    var OK = "Skopiowano link do schowka. Wklej go teraz w bezpieczne miejsce, na przykład do notatek.";

    przycisk.addEventListener("click", function () {
        if (navigator.clipboard && window.isSecureContext) {
            navigator.clipboard.writeText(link).then(function () {
                ogloszenie(OK);
            }, function () {
                ogloszenie(kopiujZapasowo() ? OK : BLAD);
            });
        } else {
            ogloszenie(kopiujZapasowo() ? OK : BLAD);
        }
    });
    przycisk.hidden = false;
});
