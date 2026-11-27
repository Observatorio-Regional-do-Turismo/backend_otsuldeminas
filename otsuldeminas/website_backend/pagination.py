from rest_framework.pagination import PageNumberPagination


class StandardPageNumberPagination(PageNumberPagination):
	"""Default DRF pagination supporting per-request page_size (10 for carousels, 20 for lists, up to 200 for selects)."""

	page_size = 20
	page_size_query_param = "page_size"
	max_page_size = 200
