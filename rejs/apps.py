from django.apps import AppConfig


class RejsConfig(AppConfig):
	default_auto_field = "django.db.models.BigAutoField"
	name = "rejs"
	verbose_name = "Zgłoszenia na rejsy"

	def ready(self):
		import rejs.klucze  # noqa: F401
		import rejs.signals  # noqa: F401
		from rejs import dziennik

		dziennik.podlacz()

		from django.db.models.signals import post_migrate

		from rejs.szablony_domyslne import uzupelnij_szablony
		from rejs.uprawnienia import ustaw_role

		post_migrate.connect(lambda sender, **kw: ustaw_role() if sender.name == "rejs" else None, weak=False, dispatch_uid="rejs-role")
		post_migrate.connect(
			lambda sender, **kw: uzupelnij_szablony() if sender.name == "rejs" else None, weak=False, dispatch_uid="rejs-szablony"
		)
