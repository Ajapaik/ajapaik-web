from django.contrib.auth.decorators import user_passes_test
from django.shortcuts import render

from ajapaik.ajapaik.forms import CsvImportForm
from ajapaik.ajapaik_upload.csv_import.services import import_photos_from_csv


@user_passes_test(
    lambda u: u.groups.filter(name="csv_uploaders").exists(), login_url="/admin/"
)
def csv_import(request):
    if request.method == "GET":
        form = CsvImportForm
        return render(request, "csv/csv-import.html", {"form": form})

    if request.method == "POST":
        csv_file = request.FILES["csv_file"]
        decoded_file = csv_file.read().decode("utf-8").splitlines()
        result = import_photos_from_csv(
            decoded_file,
            request.FILES.get("zip_file"),
            request.get_user().profile,
        )

        form = CsvImportForm
        return render(
            request,
            "csv/csv-import.html",
            {
                "form": form,
                "errors": result.errors,
                "success": "OK" if result.success else None,
            },
        )