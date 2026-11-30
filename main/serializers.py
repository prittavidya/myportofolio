from django.utils import timezone
from django.utils.html import strip_tags
from rest_framework import serializers

from main.models import Achievement, Experience


class AchievementSerializer(serializers.ModelSerializer):
    # `starred_by` sengaja tidak diekspos: API hanya memberi jumlah star dan status
    # star milik pengguna yang sedang login, agar daftar akun tidak bocor ke publik.
    star_count = serializers.SerializerMethodField()
    is_starred = serializers.SerializerMethodField()

    class Meta:
        model = Achievement
        fields = ["id", "name", "issuer", "year", "description", "star_count", "is_starred"]
        read_only_fields = ["id"]

    # Serializer tidak menjalankan AchievementForm, jadi aturan pembersihan yang
    # sama perlu ada di sini. Escaping di JavaScript tetap diperlukan saat menampilkan.
    def _clean_required_text(self, value):
        value = strip_tags(value).strip()
        if not value:
            raise serializers.ValidationError("Field ini tidak boleh hanya berisi tag HTML.")
        return value

    def validate_name(self, value):
        return self._clean_required_text(value)

    def validate_issuer(self, value):
        return self._clean_required_text(value)

    def validate_description(self, value):
        return strip_tags(value).strip()

    def get_star_count(self, obj):
        # len(.all()) memakai hasil prefetch_related; .count() selalu query ulang per objek
        return len(obj.starred_by.all())

    def get_is_starred(self, obj):
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return False
        return request.user in obj.starred_by.all()


class ExperienceSerializer(serializers.ModelSerializer):
    is_ongoing = serializers.BooleanField(read_only=True)

    class Meta:
        model = Experience
        fields = [
            "id", "title", "description", "category", "thumbnail",
            "started_at", "ended_at", "is_ongoing",
        ]
        read_only_fields = ["id"]

    def _clean_required_text(self, value):
        value = strip_tags(value).strip()
        if not value:
            raise serializers.ValidationError("Field ini tidak boleh kosong atau hanya berisi tag HTML.")
        return value

    def validate_title(self, value):
        return self._clean_required_text(value)

    def validate_description(self, value):
        return self._clean_required_text(value)

    def validate_started_at(self, value):
        if value > timezone.now():
            raise serializers.ValidationError("Tanggal mulai tidak boleh di masa depan.")
        return value

    def validate(self, attrs):
        # Pada PATCH, field yang tidak dikirim diambil dari data yang tersimpan.
        started_at = attrs.get("started_at", getattr(self.instance, "started_at", None))
        ended_at = attrs.get("ended_at", getattr(self.instance, "ended_at", None))
        if started_at and ended_at and ended_at < started_at:
            raise serializers.ValidationError(
                {"ended_at": "Tanggal selesai tidak boleh sebelum tanggal mulai."}
            )
        return attrs
