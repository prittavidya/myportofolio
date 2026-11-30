import uuid

from django.contrib.auth.models import Group, User
from django.urls import reverse
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase

import datetime

from django.utils import timezone

from main.models import Achievement, Experience


class AchievementAPITest(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser(
            username="owner", password="test-password", email="owner@example.com",
        )
        self.visitor = User.objects.create_user(username="visitor", password="test-password")
        self.editor = User.objects.create_user(username="editor", password="test-password")
        # Grup Editor dibuat oleh migrasi 0007_create_editor_group
        self.editor.groups.add(Group.objects.get(name="Editor"))
        self.achievement = Achievement.objects.create(
            name="Juara 1 Hackathon", issuer="Fasilkom UI", year=2026,
            description="Kompetisi tingkat fakultas.",
        )
        self.list_url = reverse("api:achievement-list")
        self.detail_url = reverse("api:achievement-detail", args=[self.achievement.id])
        self.star_url = reverse("api:achievement-star", args=[self.achievement.id])
        self.payload = {
            "name": "Dean's List", "issuer": "Universitas Indonesia",
            "year": 2025, "description": "",
        }

    def test_public_list_and_detail(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data[0]["id"], str(self.achievement.id))
        self.assertFalse(response.data[0]["is_starred"])
        self.assertNotIn("fields", response.data[0])
        self.assertEqual(self.client.get(self.detail_url).status_code, status.HTTP_200_OK)

    def test_search_and_empty_results(self):
        response = self.client.get(self.list_url, {"name": "HACKATHON"})
        self.assertEqual(len(response.data), 1)
        response = self.client.get(self.list_url, {"name": "not-found"})
        self.assertEqual(response.data, [])

    def test_missing_achievement(self):
        url = reverse("api:achievement-detail", args=[uuid.uuid4()])
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    def test_guest_and_visitor_cannot_write(self):
        # Tamu mendapat 401 karena TokenAuthentication (kelas autentikasi pertama)
        # mengirim header WWW-Authenticate; pengguna login tanpa hak mendapat 403.
        for user, expected in ((None, 401), (self.visitor, 403)):
            with self.subTest(user=user):
                self.client.force_authenticate(user=user)
                self.assertEqual(self.client.post(self.list_url, self.payload, format="json").status_code, expected)
                self.assertEqual(self.client.patch(self.detail_url, {"name": "Changed"}, format="json").status_code, expected)
                self.assertEqual(self.client.put(self.detail_url, self.payload, format="json").status_code, expected)
                self.assertEqual(self.client.delete(self.detail_url).status_code, expected)
        self.assertEqual(Achievement.objects.count(), 1)
        self.achievement.refresh_from_db()
        self.assertEqual(self.achievement.name, "Juara 1 Hackathon")

    def test_owner_can_create(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Achievement.objects.filter(pk=response.data["id"]).exists())

    def test_validation(self):
        self.client.force_authenticate(user=self.owner)
        for changes, field in [
            ({"name": "   "}, "name"),
            ({"name": '<img src="x" onerror="alert(1)">'}, "name"),
            ({"issuer": "<b></b>"}, "issuer"),
            ({"year": "bukan-angka"}, "year"),
        ]:
            with self.subTest(changes=changes):
                response = self.client.post(self.list_url, {**self.payload, **changes}, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)
        self.assertEqual(Achievement.objects.count(), 1)

    def test_html_tags_are_stripped(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.post(self.list_url, {
            **self.payload,
            "name": "<script>alert(1)</script>Lomba",
            "description": "<img src=x onerror=alert(1)>Deskripsi",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "alert(1)Lomba")
        self.assertEqual(response.data["description"], "Deskripsi")

    def test_patch_put_and_delete(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.patch(self.detail_url, {"name": "Changed"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.achievement.refresh_from_db()
        self.assertEqual(self.achievement.name, "Changed")
        self.assertEqual(self.achievement.description, "Kompetisi tingkat fakultas.")
        response = self.client.put(self.detail_url, {"name": "Incomplete"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self.client.put(self.detail_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(response.content, b"")
        self.assertFalse(Achievement.objects.filter(pk=self.achievement.id).exists())

    def test_star_requires_login_and_toggles(self):
        self.assertEqual(self.client.post(self.star_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.achievement.starred_by.count(), 0)
        self.client.force_authenticate(user=self.visitor)
        response = self.client.post(self.star_url)
        self.assertTrue(response.data["is_starred"])
        self.assertEqual(response.data["star_count"], 1)
        response = self.client.post(self.star_url)
        self.assertFalse(response.data["is_starred"])
        self.assertEqual(response.data["star_count"], 0)

    def test_star_always_uses_request_user(self):
        self.client.force_authenticate(user=self.visitor)
        response = self.client.post(self.star_url, {"user": self.owner.id}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(list(self.achievement.starred_by.all()), [self.visitor])

    def test_computed_fields_are_read_only(self):
        self.client.force_authenticate(user=self.owner)
        forged_id = str(uuid.uuid4())
        response = self.client.post(self.list_url, {
            **self.payload, "id": forged_id, "star_count": 99, "is_starred": True,
            "starred_by": [self.visitor.id],
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(response.data["id"], forged_id)
        self.assertEqual(response.data["star_count"], 0)
        self.assertFalse(response.data["is_starred"])

    def test_response_does_not_leak_starring_users(self):
        self.achievement.starred_by.add(self.visitor)
        response = self.client.get(self.detail_url, HTTP_ACCEPT="application/json")
        self.assertEqual(
            set(response.data),
            {"id", "name", "issuer", "year", "description", "star_count", "is_starred"},
        )
        self.assertNotContains(response, "visitor")

    def test_list_query_count_does_not_grow_per_achievement(self):
        for number in range(5):
            achievement = Achievement.objects.create(name=f"Lomba {number}", issuer="UI", year=2026)
            achievement.starred_by.add(self.visitor)
        # Satu query daftar achievement dan satu query prefetch starred_by
        with self.assertNumQueries(2):
            response = self.client.get(self.list_url, HTTP_ACCEPT="application/json")
        self.assertEqual(response.data[-1]["star_count"], 1)

    def test_editor_can_update_but_not_create_or_delete(self):
        self.client.force_authenticate(user=self.editor)
        response = self.client.patch(self.detail_url, {"name": "Changed"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.achievement.refresh_from_db()
        self.assertEqual(self.achievement.name, "Changed")
        response = self.client.put(self.detail_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.achievement.refresh_from_db()
        self.assertEqual(self.achievement.name, "Dean's List")
        response = self.client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Achievement.objects.count(), 1)
        self.assertTrue(Achievement.objects.filter(pk=self.achievement.id).exists())

    def test_editor_can_star(self):
        self.client.force_authenticate(user=self.editor)
        response = self.client.post(self.star_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["is_starred"])

    def test_staff_without_editor_group_cannot_manage(self):
        self.visitor.is_staff = True
        self.visitor.save()
        self.client.force_authenticate(user=self.visitor)
        response = self.client.patch(self.detail_url, {"name": "Changed"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.achievement.refresh_from_db()
        self.assertEqual(self.achievement.name, "Juara 1 Hackathon")

    def test_wrong_method(self):
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(self.client.delete(self.list_url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.get(self.star_url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_session_write_without_csrf_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        self.assertTrue(client.login(username="owner", password="test-password"))
        response = client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Achievement.objects.count(), 1)

    def test_session_star_without_csrf_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        self.assertTrue(client.login(username="visitor", password="test-password"))
        response = client.post(self.star_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.achievement.starred_by.count(), 0)

    def test_session_write_with_csrf_succeeds(self):
        client = APIClient(enforce_csrf_checks=True)
        client.login(username="owner", password="test-password")
        # Halaman Achievements selalu mengirim cookie CSRF (ensure_csrf_cookie)
        page = client.get(reverse("main:show_achievements"))
        self.assertEqual(page.status_code, status.HTTP_200_OK)
        token = client.cookies["csrftoken"].value
        response = client.post(
            self.list_url, self.payload, format="json", HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_browsable_api_renders(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.list_url, HTTP_ACCEPT="text/html")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("text/html", response["Content-Type"])


class TokenAuthAPITest(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser(
            username="owner", password="test-password", email="owner@example.com",
        )
        self.visitor = User.objects.create_user(username="visitor", password="test-password")
        self.token_url = reverse("api:api_token_auth")
        self.logout_url = reverse("api:api_logout")
        self.list_url = reverse("api:achievement-list")
        self.payload = {
            "name": "Dean's List", "issuer": "Universitas Indonesia",
            "year": 2025, "description": "",
        }

    def _obtain_token(self, username="owner", password="test-password"):
        return self.client.post(
            self.token_url, {"username": username, "password": password}, format="json",
        )

    def test_obtain_token_with_valid_credentials(self):
        response = self._obtain_token()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["token"], Token.objects.get(user=self.owner).key)

    def test_obtain_token_with_wrong_password(self):
        response = self._obtain_token(password="salah")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Token.objects.exists())

    def test_owner_can_create_with_token_without_csrf(self):
        token = self._obtain_token().data["token"]
        client = APIClient(enforce_csrf_checks=True)
        client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        response = client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Achievement.objects.filter(name="Dean's List").exists())

    def test_visitor_token_cannot_create(self):
        token = self._obtain_token(username="visitor").data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        response = self.client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_token_is_rejected_with_401(self):
        self.client.credentials(HTTP_AUTHORIZATION="Token token-palsu")
        response = self.client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(Achievement.objects.exists())

    def test_public_list_does_not_need_token(self):
        self.assertEqual(self.client.get(self.list_url).status_code, status.HTTP_200_OK)

    def test_logout_revokes_token(self):
        token = self._obtain_token().data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        response = self.client.post(self.logout_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Token.objects.filter(key=token).exists())

        # Token yang sudah dicabut tidak bisa dipakai lagi.
        response = self.client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_requires_authentication(self):
        self.assertEqual(self.client.post(self.logout_url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_only_accepts_post(self):
        token = self._obtain_token().data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.get(self.logout_url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class ExperienceAPITest(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser(
            username="owner", password="test-password", email="owner@example.com",
        )
        self.visitor = User.objects.create_user(username="visitor", password="test-password")
        self.experience = Experience.objects.create(
            title="Asisten Dosen PBP",
            description="Membantu mahasiswa memahami pengembangan web.",
            category="part-time",
            started_at=timezone.make_aware(datetime.datetime(2026, 2, 1)),
        )
        self.list_url = reverse("api:experience-list")
        self.detail_url = reverse("api:experience-detail", args=[self.experience.id])
        self.payload = {
            "title": "Software Engineer Intern",
            "description": "Membangun aplikasi mobile.",
            "category": "internship",
            "thumbnail": "https://example.com/logo.png",
            "started_at": "2025-06-01T00:00:00Z",
            "ended_at": "2025-08-31T00:00:00Z",
        }

    def _auth(self, user):
        token = Token.objects.create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")

    def test_public_list_and_detail(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data[0]["title"], "Asisten Dosen PBP")
        self.assertTrue(response.data[0]["is_ongoing"])
        self.assertIsNone(response.data[0]["ended_at"])

        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["category"], "part-time")

    def test_missing_experience(self):
        url = reverse("api:experience-detail", args=[uuid.uuid4()])
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    def test_list_is_ordered_by_newest_start_date(self):
        Experience.objects.create(
            title="Lama", description="-", started_at=timezone.make_aware(datetime.datetime(2020, 1, 1)),
        )
        titles = [item["title"] for item in self.client.get(self.list_url).data]
        self.assertEqual(titles, ["Asisten Dosen PBP", "Lama"])

    def test_owner_can_create_with_token(self):
        self._auth(self.owner)
        response = self.client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        created = Experience.objects.get(title="Software Engineer Intern")
        self.assertEqual(created.started_at.date(), datetime.date(2025, 6, 1))
        self.assertFalse(response.data["is_ongoing"])

    def test_ongoing_experience_without_end_date(self):
        self._auth(self.owner)
        payload = {**self.payload, "ended_at": None, "thumbnail": None}
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data["is_ongoing"])

    def test_guest_gets_401_and_visitor_gets_403(self):
        response = self.client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        self._auth(self.visitor)
        response = self.client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Experience.objects.count(), 1)

    def test_validation(self):
        self._auth(self.owner)
        cases = {
            "title": {"title": "   "},
            "description": {"description": "<b></b>"},
            "category": {"category": "magang"},
            "thumbnail": {"thumbnail": "bukan-url"},
            "started_at": {"started_at": "2999-01-01T00:00:00Z", "ended_at": None},
            "ended_at": {"ended_at": "2025-01-01T00:00:00Z"},
        }
        for field, override in cases.items():
            with self.subTest(field=field):
                response = self.client.post(self.list_url, {**self.payload, **override}, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)
        self.assertEqual(Experience.objects.count(), 1)

    def test_html_tags_are_stripped(self):
        self._auth(self.owner)
        payload = {**self.payload, "title": "<script>x</script>Intern"}
        response = self.client.post(self.list_url, payload, format="json")
        self.assertEqual(response.data["title"], "xIntern")

    def test_detail_is_read_only(self):
        self._auth(self.owner)
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_experience_without_start_date_defaults_to_now(self):
        experience = Experience.objects.create(title="Baru", description="-")
        self.assertLessEqual(abs((timezone.now() - experience.started_at).total_seconds()), 5)

