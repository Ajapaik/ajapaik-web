from rest_framework_dataclasses.serializers import DataclassSerializer

from ajapaik.ajapaik.statistics_service import GeneralStatistics


class GeneralStatisticsSerializer(DataclassSerializer):
    class Meta:
        dataclass = GeneralStatistics
        read_only_fields = tuple(GeneralStatistics.__dataclass_fields__)
