from django.apps import AppConfig


class RejsConfig(AppConfig):
	default_auto_field = "django.db.models.BigAutoField"
	name = "rejs"
	verbose_name = "Zgłoszenia na rejsy"

	def ready(self):
		import rejs.signals  # noqa: F401
		from rejs import dziennik

		dziennik.podlacz()
