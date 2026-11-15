def adres_ip_klienta(request):
	"""Adres IP klienta za nginx (X-Real-IP), w przeciwnym razie REMOTE_ADDR."""
	ip = request.META.get("HTTP_X_REAL_IP", "").strip()
	return ip or request.META.get("REMOTE_ADDR")
