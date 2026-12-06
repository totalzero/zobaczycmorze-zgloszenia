"""Domyślne treści szablonów maili (wgrywane migracją, potem edytowane w panelu).

Zmienne w podwójnych klamrach. Lista zmiennych: rejs.poczta.OPIS_ZMIENNYCH.
"""

UWAGA_KILKA_REJSOW = (
	"Jeśli zgłosiłeś się na kilka wydarzeń, to zwracamy Twoją uwagę na to, że każde wydarzenie "
	"jest traktowane oddzielnie i dla każdego osobno rozliczane są wpłaty i osobno przeprowadzane kwalifikacje."
)

DOMYSLNE = {
	"zgloszenie_utworzone": (
		"Potwierdzenie zgłoszenia na rejs: {{ rejs }}",
		"""Cieszymy się, że postanowiłeś/postanowiłaś dołączyć do naszej załogi! Twoje zgłoszenie na rejs {{ rejs }} zostało pomyślnie zarejestrowane w systemie.

Podgląd swojego zgłoszenia oraz pozostałe informacje na temat rejsu znajdziesz pod adresem:
{{ link }}

Prosimy o wpłatę zaliczki w wysokości {{ zaliczka }} zł w ciągu {{ termin_zaliczki_dni }} dni od rejestracji na konto:
{{ nazwa_fundacji }}
{{ adres_fundacji }}

Numer rachunku bankowego{% if nazwa_banku %} w {{ nazwa_banku }}{% endif %}:
{{ numer_konta }}

W tytule wpisz: Zgłoszenie {{ id_zgloszenia }} oraz swoje imię i nazwisko.

W przypadku braku wpłaty w wyznaczonym terminie Twoje zgłoszenie nie będzie rozpatrywane.
Jeśli nie zakwalifikujesz się do uczestnictwa w rejsie, to w ciągu 7 dni od ogłoszenia listy uczestników zwrócimy Ci zaliczkę na konto, z którego została przelana.
Kwalifikacje uczestników rozpoczną się niezwłocznie po zakończeniu rejestracji.
Pierwszeństwo w udziale w imprezie będą miały osoby, które dotychczas nigdy nie płynęły w projekcie Zobaczyć Morze. Podczas kwalifikacji pod uwagę wzięte zostaną także kryteria podane w regulaminie wydarzenia, który znajdziesz na naszej stronie: {{ strona_www }}

Jeśli zrezygnujesz z udziału w imprezie przed ogłoszeniem listy osób zakwalifikowanych, nie pociągnie to za sobą żadnych negatywnych konsekwencji a wpłacone przez Ciebie kwoty zostaną zwrócone w ciągu 7 dni od poinformowania nas o rezygnacji. Jeśli jednak zrezygnujesz już po ogłoszeniu listy osób zakwalifikowanych, musisz liczyć się z ewentualnością, że w razie nie znalezienia zastępstwa na Twoje miejsce, uiszczona przez Ciebie opłata za uczestnictwo przepadnie i nie zostanie zwrócona.

Przypominamy, że zgłoszenie na rejs Zobaczyć Morze i udział w procesie kwalifikacji oznacza, że:
1. Deklarujesz przestrzeganie i nienaruszanie regulaminu jednostek i obiektów, na których impreza będzie organizowana.
2. Wyrażasz zgodę na przetwarzanie Twoich danych osobowych na potrzeby rekrutacji i organizacji imprezy Zobaczyć Morze zgodnie z naszą polityką prywatności.

Po zakwalifikowaniu do udziału w rejsie Zobaczyć Morze poprosimy Cię o:
1. uiszczenie pozostałej opłaty za udział w rejsie, to jest {{ reszta_do_zaplaty }} zł, w nieprzekraczalnym terminie {{ termin_doplaty_dni }} dni od otrzymania potwierdzenia uczestnictwa w imprezie,
2. podanie dodatkowych danych, takich jak numer PESEL, numer dowodu osobistego lub paszportu (będą niezbędne do zgłoszenia do ubezpieczenia),
3. przesłanie orzeczenia o stopniu niepełnosprawności, w przypadku osób z dysfunkcją wzroku (niezbędne do rozliczenia dotacji z Ministerstwa Sportu i Turystyki).

Niespełnienie któregokolwiek z tych wymogów uniemożliwi udział w rejsie.
Zaznaczamy, że opłata {{ cena }} zł stanowi część rzeczywistych kosztów uczestnictwa w rejsie. Resztę kosztów pokrywa Fundacja ze środków pozyskanych od donatorów oraz z dotacji Ministerstwa Sportu i Turystyki.

W razie pytań i wątpliwości prosimy o kontakt pod adresem {{ email_fundacji }}{% if kontakt_telefoniczny %} lub bezpośrednio z:
{{ kontakt_telefoniczny }}{% endif %}

Zachęcamy też do dołączenia do naszej listy dyskusyjnej:
https://groups.google.com/forum/m/#!forum/lista-zobaczycmorze
lub grupy na Facebooku Zobaczyć Morze & Przyjaciele.
Znajdziesz tam grono życzliwych osób, które chętnie rozwieją wszelkie Twoje wątpliwości.

Pozdrawiamy serdecznie,
zespół Fundacji Zobaczyć Morze""",
	),
	"zakwalifikowany": (
		"Potwierdzamy zakwalifikowanie na rejs {{ rejs }}",
		"""Potwierdzamy, że zakwalifikowaliśmy Cię do udziału w wydarzeniu {{ rejs }}.

Prosimy o uzupełnienie danych do ubezpieczenia i listy załogi na stronie zgłoszenia:
{{ link }}

Podsumowanie finansów:
wpłacono: {{ suma_wplat }} zł
pozostało do zapłaty: {{ do_zaplaty }} zł

Jeśli występuje nadpłata, zwrócimy Ci pieniądze jak najszybciej.

""" + UWAGA_KILKA_REJSOW + """

W przypadku wątpliwości prosimy o kontakt.""",
	),
	"odrzucony": (
		"Odrzucone zgłoszenie na rejs {{ rejs }}",
		"""Z przykrością informujemy, że Twoje zgłoszenie udziału w wydarzeniu {{ rejs }} zostało odrzucone.
Zachęcamy Cię jednak do udziału w naszych pozostałych wydarzeniach lub ponownej próby w przyszłym roku. Aktualne rejsy znajdziesz na stronie:
{{ strona_www }}

Podsumowanie finansów:
suma wpłat: {{ suma_wplat }} zł

Wpłacone kwoty zwrócimy Ci jak najszybciej.
""" + UWAGA_KILKA_REJSOW + """

W przypadku wątpliwości prosimy o kontakt.""",
	),
	"lista_rezerwowa": (
		"Lista rezerwowa na rejs {{ rejs }}",
		"""Dzień dobry {{ imie }},
wszystkie miejsca na rejs {{ rejs }} są obecnie zajęte, więc wpisaliśmy Twoje zgłoszenie na listę rezerwową. Jeśli zwolni się miejsce, odezwiemy się do Ciebie.

Stan zgłoszenia sprawdzisz na stronie:
{{ link }}""",
	),
	"rezygnacja": (
		"Potwierdzenie rezygnacji z rejsu {{ rejs }}",
		"""Dzień dobry {{ imie }},
potwierdzamy, że zrezygnowałeś lub zrezygnowałaś z udziału w rejsie {{ rejs }}.

Suma Twoich wpłat: {{ suma_wplat }} zł. O zwrocie wpłat zdecydujemy zgodnie z zasadami opisanymi w mailu z potwierdzeniem zgłoszenia i skontaktujemy się z Tobą.

Jeśli to pomyłka, napisz do nas jak najszybciej: {{ email_fundacji }}.""",
	),
	"wachta": (
		"Dodano do wachty {{ wachta }}",
		"""Dzień dobry {{ imie }} {{ nazwisko }},
dodaliśmy Cię do wachty {{ wachta }}.

Więcej szczegółów, w tym skład wachty, znajdziesz na stronie zgłoszenia:
{{ link }}""",
	),
	"wplata": (
		"Zarejestrowaliśmy nową wpłatę {{ imie }} {{ nazwisko }}",
		"""Potwierdzamy przyjęcie Twojej wpłaty w wysokości {{ kwota }} zł.
Pamiętaj, że wpłata nie oznacza zakwalifikowania się do udziału w wydarzeniu. O kwalifikacji poinformujemy Cię lub poinformowaliśmy w osobnym mailu.
Jeśli odrzucimy Twoje zgłoszenie, zwrócimy Ci całość wpłaconej kwoty.
""" + UWAGA_KILKA_REJSOW + """

Podsumowanie:
Nazwa wydarzenia: {{ rejs }}
Identyfikator zgłoszenia: {{ id_zgloszenia }}
Uczestnik: {{ imie }} {{ nazwisko }}
Data rozpoczęcia wydarzenia: {{ rejs_od }}
Data zakończenia wydarzenia: {{ rejs_do }}
Koszt wydarzenia: {{ cena }} zł
Suma wpłat: {{ suma_wplat }} zł

Szczegóły zgłoszenia:
{{ link }}""",
	),
	"zwrot": (
		"Zwrot wpłaconych środków {{ imie }} {{ nazwisko }}",
		"""Potwierdzamy zwrot wpłaconych przez Ciebie środków w wysokości {{ kwota }} zł.
Środki trafią na konto, z którego dokonano wpłaty, lub przekazem pocztowym, jeśli w ten sposób została dokonana wpłata.

""" + UWAGA_KILKA_REJSOW + """

Podsumowanie:
Nazwa wydarzenia: {{ rejs }}
Saldo: {{ suma_wplat }} zł""",
	),
	"ogloszenie": (
		"Nowe ogłoszenie dla rejsu: {{ rejs }}",
		"""Dzień dobry {{ imie }},
do rejsu {{ rejs }} zostało dodane nowe ogłoszenie.

{{ tytul_ogloszenia }}

{{ tresc_ogloszenia }}

Wszystkie ogłoszenia znajdziesz na stronie zgłoszenia:
{{ link }}""",
	),
	"ponaglenie_zaliczka": (
		"Przypomnienie o zaliczce za rejs {{ rejs }}",
		"""Dzień dobry {{ imie }},
przypominamy o wpłacie zaliczki za rejs {{ rejs }}. Do wpłaty zostało: {{ brakujaca_zaliczka }} zł.

Dane do przelewu:
{{ nazwa_fundacji }}
{{ adres_fundacji }}
Numer rachunku: {{ numer_konta }}
Tytuł: Zgłoszenie {{ id_zgloszenia }}, {{ imie }} {{ nazwisko }}

Możesz też zapłacić na stronie zgłoszenia:
{{ link }}

Jeśli wpłata została już wysłana, zignoruj tę wiadomość.""",
	),
	"ponaglenie_doplata": (
		"Przypomnienie o dopłacie za rejs {{ rejs }}",
		"""Dzień dobry {{ imie }},
przypominamy o dopłacie za rejs {{ rejs }}. Wpłaciłeś lub wpłaciłaś dotąd {{ suma_wplat }} zł, do zapłaty zostało {{ do_zaplaty }} zł.

Dane do przelewu:
{{ nazwa_fundacji }}
{{ adres_fundacji }}
Numer rachunku: {{ numer_konta }}
Tytuł: Zgłoszenie {{ id_zgloszenia }}, {{ imie }} {{ nazwisko }}

Możesz też zapłacić na stronie zgłoszenia:
{{ link }}

Jeśli wpłata została już wysłana, zignoruj tę wiadomość.""",
	),
	"ponaglenie_dane": (
		"Brakujące dane do rejsu {{ rejs }}",
		"""Dzień dobry {{ imie }},
do ubezpieczenia i listy załogi (Crew List) na rejs {{ rejs }} potrzebujemy jeszcze Twoich danych: {{ brakujace_dane }}.

Uzupełnisz je na stronie zgłoszenia:
{{ link }}""",
	),
}


def uzupelnij_szablony(**kwargs):
	"""Zakłada brakujące szablony i wypełnia puste pola treścią z tego pliku
	(po każdej migracji, czyli przy każdym wdrożeniu). Poprawionych w panelu
	treści nie rusza."""
	from .dziennik import wylaczony
	from .models import SzablonMaila

	with wylaczony():
		for kod, (temat, tresc) in DOMYSLNE.items():
			s, nowy = SzablonMaila.objects.get_or_create(kod=kod, defaults={"temat": temat, "tresc": tresc})
			if nowy:
				continue
			zmiany = {}
			if not (s.temat or "").strip():
				zmiany["temat"] = temat
			if not (s.tresc or "").strip():
				zmiany["tresc"] = tresc
			if zmiany:
				SzablonMaila.objects.filter(pk=s.pk).update(**zmiany)
