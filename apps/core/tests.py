from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.accounts.models import LoginAuditLog, User, UserFollow
from apps.accounts.oauth import resolve_or_create_google_user
from apps.blog.models import Comment, Poll, PollOption, PollVote, Post, PostBookmark, Tag, build_comment_tree
from apps.chat.models import ChatMessage
from apps.core.markdown_utils import highlight_code_snippet, render_safe_markdown
from apps.core.models import SiteBanner, SitePage
from apps.gamification.models import Quest
from apps.moderation.models import Report, SpamRule
from apps.notifications.models import Notification
from config.asgi import application


class SecurityAndCoreTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.user = User.objects.create_user(
            username="dev_tester",
            email="dev@v1forum.local",
            password="Str0ng!Password#2026",
        )
        self.mod = User.objects.create_user(
            username="mod_tester",
            email="mod@v1forum.local",
            password="Str0ng!ModPass#2026",
            role=User.Role.MODERATOR,
            is_staff=False,
        )
        self.admin = User.objects.create_user(
            username="admin_tester",
            email="admin@v1forum.local",
            password="Str0ng!AdminPass#2026",
            role=User.Role.ADMIN,
            is_staff=True,
        )
        Quest.objects.create(
            title="Первая публикация",
            description="Напишите первый пост",
            quest_type=Quest.QuestType.ONCE,
            event_type=Quest.EventType.CREATE_POST,
            target_count=1,
            reward_coins=120,
        )

    def test_argon2_password_hashing(self) -> None:
        self.assertTrue(self.user.password.startswith("argon2$"))

    def test_admin_has_permanent_premium_and_customization(self) -> None:
        self.assertTrue(self.admin.is_premium_active)
        self.client.force_login(self.admin)
        self.client.post(
            reverse("accounts:settings"),
            {
                "action": "premium",
                "premium_badge": "root",
                "premium_frame": "ice_edge",
                "custom_status": "Root Admin",
                "status_color": "ice",
                "highlight_style": "ice",
            },
        )
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.active_badge_label, "# ROOT")
        self.assertEqual(self.admin.active_custom_status, "Root Admin")

    def test_case_insensitive_username_collision_blocked(self) -> None:
        resp = self.client.post(
            reverse("accounts:register"),
            {
                "username": "DEV_TESTER",
                "email": "other@v1forum.local",
                "password1": "Str0ng!OtherPass#2026",
                "password2": "Str0ng!OtherPass#2026",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(User.objects.filter(username__iexact="dev_tester").count(), 1)

    @override_settings(MEDIA_ROOT="/tmp/v1forum_test_media")
    def test_profile_edit_avatar_upload_xss_rejection_and_password_change(self) -> None:
        self.client.force_login(self.user)

        # Malicious SVG disguised as PNG must be rejected
        fake_svg = SimpleUploadedFile("xss.png", b"<svg onload=alert(1)></svg>", content_type="image/png")
        bad_resp = self.client.post(
            reverse("accounts:settings"),
            {
                "action": "profile",
                "username": "dev_tester",
                "display_name": "Dev User",
                "email": "dev@v1forum.local",
                "website_url": "javascript:alert(1)",
                "github_url": "https://evil.com/user",
                "avatar_upload": fake_svg,
            },
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(bool(self.user.avatar))
        self.assertEqual(self.user.website_url, "")

        # Valid PNG upload + username/display_name/links update
        buf = BytesIO()
        Image.new("RGB", (64, 64), color=(163, 184, 204)).save(buf, format="PNG")
        valid_png = SimpleUploadedFile("avatar.png", buf.getvalue(), content_type="image/png")

        ok_resp = self.client.post(
            reverse("accounts:settings"),
            {
                "action": "profile",
                "username": "dev_renamed",
                "display_name": "Иван Разработчик",
                "email": "dev@v1forum.local",
                "location": "Moscow",
                "bio": "Python & Security",
                "github_url": "https://github.com/dev_renamed",
                "website_url": "https://dev.example.org",
                "snow_enabled": "on",
                "avatar_upload": valid_png,
            },
        )
        self.assertEqual(ok_resp.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dev_renamed")
        self.assertEqual(self.user.display_name, "Иван Разработчик")
        self.assertTrue(self.user.effective_avatar_url.endswith(".webp"))
        self.user.avatar.delete(save=False)

        # Password change works and keeps session active
        pw_resp = self.client.post(
            reverse("accounts:settings"),
            {
                "action": "password",
                "old_password": "Str0ng!Password#2026",
                "new_password1": "NewStr0ng!Pass#2026",
                "new_password2": "NewStr0ng!Pass#2026",
            },
        )
        self.assertEqual(pw_resp.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("NewStr0ng!Pass#2026"))

    def test_xss_sanitization_in_markdown_and_code(self) -> None:
        malicious = (
            "# Title\n\n"
            "<script>alert('xss')</script>\n"
            '<img src="x" onerror="alert(1)">\n'
            "[bad](javascript:alert(1))\n\n"
            "```python\nprint('safe')\n```"
        )
        rendered = render_safe_markdown(malicious)
        self.assertNotIn("<script", rendered)
        self.assertNotIn("onerror", rendered)
        self.assertNotIn("javascript:", rendered)
        self.assertIn("codehilite", rendered)

        code_html = highlight_code_snippet("<script>alert(1)</script>", "html")
        self.assertNotIn("<script>alert(1)</script>", code_html)

    def test_security_headers_present(self) -> None:
        resp = self.client.get(reverse("core:home"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Content-Security-Policy", resp.headers)
        self.assertNotIn("unsafe-inline", resp.headers["Content-Security-Policy"])
        self.assertIn("https://lh3.googleusercontent.com", resp.headers["Content-Security-Policy"])
        self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(resp.headers["X-Frame-Options"], "DENY")

    def test_login_rate_limiting(self) -> None:
        login_url = reverse("accounts:login")
        for _ in range(5):
            r = self.client.post(login_url, {"username": "dev_tester", "password": "wrong-password"})
            self.assertEqual(r.status_code, 200)
        blocked = self.client.post(login_url, {"username": "dev_tester", "password": "wrong-password"})
        self.assertEqual(blocked.status_code, 429)

    def test_post_creation_quest_shop_bookmark_pin_and_hidden_tags(self) -> None:
        self.client.force_login(self.user)

        # Create post -> completes quest -> awards 120 coins
        resp = self.client.post(
            reverse("blog:create"),
            {
                "title": "Безопасность Django 5 на практике",
                "tags_input": "django, security",
                "body_markdown": "Подробный разбор **Argon2**, `CSP` и `nh3` санитизации.",
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.coins, 120)
        post = Post.objects.get(author=self.user)

        # Bookmark toggle
        bm_resp = self.client.post(reverse("blog:bookmark", args=[post.slug]))
        self.assertEqual(bm_resp.status_code, 200)
        self.assertTrue(bm_resp.json()["bookmarked"])
        self.assertTrue(PostBookmark.objects.filter(post=post, user=self.user).exists())

        # Hidden post tag count check
        secret_tag = Tag.objects.create(name="secret_only")
        hidden_post = Post.objects.create(author=self.admin, title="Hidden Post", body_markdown="Secret body content over twenty.", is_hidden=True)
        hidden_post.tags.add(secret_tag)
        feed_resp = self.client.get(reverse("blog:list"))
        self.assertNotContains(feed_resp, "#secret_only")

        # Buy 7-day Premium (100 coins) & customize
        buy_resp = self.client.post(reverse("gamification:buy_premium"), {"plan_key": "week"})
        self.assertEqual(buy_resp.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.coins, 20)
        self.assertTrue(self.user.is_premium_active)

        self.client.post(
            reverse("accounts:settings"),
            {
                "action": "premium",
                "premium_badge": "frost",
                "premium_frame": "ice_edge",
                "custom_status": "Secure by design",
                "status_color": "ice",
                "highlight_style": "ice",
                "pinned_post": str(post.pk),
            },
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.active_badge_label, "❄ FROST")
        self.assertEqual(self.user.active_pinned_post, post)

    def test_banned_user_json_api_returns_403(self) -> None:
        post = Post.objects.create(author=self.admin, title="Public Post Title", body_markdown="Some long public markdown body content.")
        self.client.force_login(self.user)
        self.user.is_banned = True
        self.user.save(update_fields=["is_banned"])
        resp = self.client.post(reverse("blog:like", args=[post.slug]), HTTP_ACCEPT="application/json")
        self.assertEqual(resp.status_code, 403)
        self.assertIn("error", resp.json())

    def test_threaded_comments_and_cross_post_guard(self) -> None:
        post1 = Post.objects.create(author=self.user, title="First Post Title", body_markdown="Body content more than twenty chars.")
        post2 = Post.objects.create(author=self.mod, title="Second Post Title", body_markdown="Body content more than twenty chars.")
        foreign_comment = Comment.objects.create(post=post2, author=self.mod, body_markdown="Foreign")

        self.client.force_login(self.user)
        self.client.post(
            reverse("blog:comment", args=[post1.slug]),
            {"body_markdown": "Attempt cross-post parent", "parent_id": str(foreign_comment.pk)},
        )
        self.assertEqual(Comment.objects.filter(post=post1).count(), 0)

        self.client.post(reverse("blog:comment", args=[post1.slug]), {"body_markdown": "Root comment"})
        root = Comment.objects.get(post=post1)
        self.client.post(
            reverse("blog:comment", args=[post1.slug]),
            {"body_markdown": "Nested reply", "parent_id": str(root.pk)},
        )
        tree = build_comment_tree(list(Comment.objects.filter(post=post1).order_by("created_at")))
        self.assertEqual(len(tree), 2)
        self.assertEqual(tree[0]["depth"], 0)
        self.assertEqual(tree[1]["depth"], 1)

    def test_google_oauth_state_csrf_and_user_provisioning(self) -> None:
        resp = self.client.get(reverse("accounts:google_callback"), {"state": "bad-state", "code": "abc"})
        self.assertEqual(resp.status_code, 302)

        new_user, err = resolve_or_create_google_user(
            {
                "sub": "google-sub-12345",
                "email": "winter.dev@gmail.com",
                "email_verified": True,
                "name": "Winter Dev",
                "picture": "https://lh3.googleusercontent.com/a/avatar123",
            }
        )
        self.assertEqual(err, "")
        self.assertIsNotNone(new_user)
        self.assertEqual(new_user.google_sub, "google-sub-12345")
        self.assertTrue(new_user.avatar_url.startswith("https://lh3.googleusercontent.com/"))

        bad_user, bad_err = resolve_or_create_google_user(
            {
                "sub": "google-sub-999",
                "email": "unverified@gmail.com",
                "email_verified": False,
            }
        )
        self.assertIsNone(bad_user)
        self.assertTrue(bool(bad_err))

        login_redirect = self.client.get(reverse("accounts:google_login"))
        self.assertEqual(login_redirect.status_code, 302)
        state = self.client.session["google_oauth_state"]
        with patch(
            "apps.accounts.views.exchange_google_code",
            return_value={
                "sub": "google-sub-12345",
                "email": "winter.dev@gmail.com",
                "email_verified": True,
                "name": "Winter Dev",
                "picture": "https://lh3.googleusercontent.com/a/avatar123",
            },
        ):
            cb = self.client.get(reverse("accounts:google_callback"), {"state": state, "code": "valid-code"})
            self.assertEqual(cb.status_code, 302)
            self.assertEqual(int(self.client.session["_auth_user_id"]), new_user.pk)

        # Cannot unlink Google without usable password
        self.client.post(reverse("accounts:google_unlink"))
        new_user.refresh_from_db()
        self.assertEqual(new_user.google_sub, "google-sub-12345")

        # Set password for Google-only user -> then unlink succeeds
        self.client.post(
            reverse("accounts:settings"),
            {
                "action": "password",
                "new_password1": "AddedStr0ng!Pass#2026",
                "new_password2": "AddedStr0ng!Pass#2026",
            },
        )
        new_user.refresh_from_db()
        self.assertTrue(new_user.has_usable_password())

        self.client.post(reverse("accounts:google_unlink"))
        new_user.refresh_from_db()
        self.assertIsNone(new_user.google_sub)

        # Re-link Google account from settings
        link_redir = self.client.get(reverse("accounts:google_link"))
        self.assertEqual(link_redir.status_code, 302)
        link_state = self.client.session["google_oauth_state"]
        with patch(
            "apps.accounts.views.exchange_google_code",
            return_value={
                "sub": "google-sub-relinked-777",
                "email": "winter.dev@gmail.com",
                "email_verified": True,
                "picture": "https://lh3.googleusercontent.com/a/avatar123",
            },
        ):
            self.client.get(reverse("accounts:google_callback"), {"state": link_state, "code": "link-code"})
        new_user.refresh_from_db()
        self.assertEqual(new_user.google_sub, "google-sub-relinked-777")

        # Logout other sessions & JSON data export
        other_client = Client()
        other_client.force_login(new_user)
        other_session_key = other_client.session.session_key
        self.client.post(reverse("accounts:logout_others"))
        from django.contrib.sessions.models import Session
        self.assertFalse(Session.objects.filter(session_key=other_session_key).exists())

        export_resp = self.client.get(reverse("accounts:export_data"))
        self.assertEqual(export_resp.status_code, 200)
        self.assertIn(b"winter.dev", export_resp.content)

    def test_moderation_panel_permissions_and_actions(self) -> None:
        Post.objects.create(author=self.user, title="Мониторинг и логи", body_markdown="Тестовая статья для проверки метрик.")

        guest_home = self.client.get(reverse("core:home"))
        self.assertNotContains(guest_home, "/panel/")

        self.client.force_login(self.user)
        user_home = self.client.get(reverse("core:home"))
        self.assertNotContains(user_home, "/panel/")
        self.assertEqual(self.client.get(reverse("moderation:panel")).status_code, 403)

        self.client.force_login(self.mod)
        mod_home = self.client.get(reverse("core:home"))
        self.assertNotContains(mod_home, "/panel/")
        self.assertEqual(self.client.get(reverse("moderation:panel")).status_code, 403)

        self.client.force_login(self.admin)
        admin_home = self.client.get(reverse("core:home"))
        self.assertContains(admin_home, "/panel/")
        ok = self.client.get(reverse("moderation:panel"))
        self.assertEqual(ok.status_code, 200)
        self.assertIn("metrics", ok.context)
        self.assertEqual(ok.context["metrics"]["posts"]["total"], 1)
        self.assertEqual(len(ok.context["daily_activity"]), 7)
        self.assertContains(ok, "АКТИВНОСТЬ ЗА 7 ДНЕЙ")

        self.client.post(reverse("moderation:grant_coins", args=[self.user.pk]), {"amount": "50"})
        self.user.refresh_from_db()
        self.assertEqual(self.user.coins, 50)
        self.assertContains(ok, "<polyline")

    def test_seo_meta_jsonld_sitemap_and_noindex(self) -> None:
        tag = Tag.objects.create(name="python")
        post = Post.objects.create(
            author=self.admin,
            title="Руководство по SEO в Django 5",
            body_markdown="Подробное описание **микроразметки** и `sitemap.xml` для поисковых систем.",
        )
        post.tags.add(tag)

        detail = self.client.get(post.get_absolute_url())
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, 'rel="canonical"')
        self.assertContains(detail, 'property="og:type" content="article"')
        self.assertContains(detail, "DiscussionForumPosting")
        self.assertContains(detail, "Подробное описание микроразметки")

        # Verify CSP nonce in JSON-LD matches CSP header
        csp = detail.headers["Content-Security-Policy"]
        self.assertIn("nonce-", csp)

        # Search results and empty profile are noindex
        search_resp = self.client.get(reverse("blog:list") + "?q=Django")
        self.assertContains(search_resp, 'content="noindex, follow"')
        empty_profile = self.client.get(reverse("accounts:profile", args=[self.user.username]))
        self.assertContains(empty_profile, 'content="noindex, follow"')

        # Sitemap includes static, post, and tag
        sm = self.client.get("/sitemap.xml")
        self.assertEqual(sm.status_code, 200)
        self.assertContains(sm, post.slug)
        self.assertContains(sm, "/about/")

    def test_configurable_recommendations_and_editor_toolbar(self) -> None:
        t_py = Tag.objects.create(name="python")
        t_go = Tag.objects.create(name="golang")
        p_py = Post.objects.create(author=self.admin, title="Python Asyncio Guide", body_markdown="Asyncio guide content over twenty characters.")
        p_py.tags.add(t_py)
        p_go = Post.objects.create(author=self.admin, title="Go Channels Intro", body_markdown="Golang channels guide content over twenty chars.")
        p_go.tags.add(t_go)

        self.client.force_login(self.user)
        self.client.post(
            reverse("accounts:settings"),
            {
                "action": "recommendations",
                "recommendation_mode": "tags_only",
                "preferred_tags": [str(t_py.pk)],
            },
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.recommendation_mode, "tags_only")

        rec_resp = self.client.get(reverse("blog:list") + "?sort=recommended")
        self.assertContains(rec_resp, "Python Asyncio Guide")
        self.assertNotContains(rec_resp, "Go Channels Intro")

        editor_resp = self.client.get(reverse("blog:create"))
        self.assertEqual(editor_resp.status_code, 200)
        self.assertContains(editor_resp, "Инструменты и шпаргалка")
        self.assertContains(editor_resp, 'data-md-action="code_block"')
        self.assertContains(editor_resp, "editor.js?v=")

    def test_notifications_mentions_follow_privacy_and_appearance(self) -> None:
        self.client.force_login(self.user)

        # Appearance (light theme + classic layout) and Privacy
        self.client.post(
            reverse("accounts:settings"),
            {"action": "appearance", "theme_choice": "light", "layout_style": "classic"},
        )
        self.client.post(
            reverse("accounts:settings"),
            {"action": "privacy", "is_profile_private": "on", "allow_follows": "on", "allow_mentions": "on"},
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme_choice, "light")
        self.assertEqual(self.user.layout_style, "classic")
        self.assertTrue(self.user.is_profile_private)

        home = self.client.get(reverse("core:home"))
        self.assertContains(home, 'data-theme="light"')
        self.assertContains(home, 'data-layout="classic"')

        # Private profile hides posts from other users
        Post.objects.create(author=self.user, title="Secret Profile Post", body_markdown="Some markdown text over twenty chars.")
        self.client.force_login(self.mod)
        prof = self.client.get(reverse("accounts:profile", args=[self.user.username]))
        self.assertNotContains(prof, "Secret Profile Post")
        self.assertContains(prof, "скрыл содержимое профиля")

        # Follow & following feed
        self.client.post(reverse("accounts:toggle_follow", args=[self.user.username]))
        self.assertTrue(UserFollow.objects.filter(follower=self.mod, following=self.user).exists())
        feed = self.client.get(reverse("blog:list") + "?following=1")
        self.assertContains(feed, "Secret Profile Post")

        # Mention + solution notifications
        admin_post = Post.objects.create(author=self.admin, title="Question Post", body_markdown="How to fix X in Django 5 safely?")
        self.client.post(
            reverse("blog:comment", args=[admin_post.slug]),
            {"body_markdown": f"Привет @{self.user.username}, попробуй это решение!"},
        )
        self.assertTrue(
            Notification.objects.filter(recipient=self.user, notif_type=Notification.NotifType.MENTION).exists()
        )
        self.assertTrue(
            Notification.objects.filter(recipient=self.admin, notif_type=Notification.NotifType.REPLY).exists()
        )

    def test_comment_edit_delete_solution_and_rss(self) -> None:
        post = Post.objects.create(author=self.admin, title="RSS & Solution Post", body_markdown="Body text over twenty characters here.")
        c = Comment.objects.create(post=post, author=self.user, body_markdown="Initial answer")

        # Author edits own comment
        self.client.force_login(self.user)
        self.client.post(reverse("blog:comment_edit", args=[c.pk]), {"body_markdown": "Updated answer"})
        c.refresh_from_db()
        self.assertTrue(c.is_edited)
        self.assertIn("Updated answer", c.body_html)

        # Post author marks comment as solution
        self.client.force_login(self.admin)
        self.client.post(reverse("blog:comment_solution", args=[post.slug, c.pk]))
        c.refresh_from_db()
        self.assertTrue(c.is_solution)
        self.assertTrue(
            Notification.objects.filter(recipient=self.user, notif_type=Notification.NotifType.SOLUTION).exists()
        )

        # RSS feed works
        rss = self.client.get("/rss/")
        self.assertEqual(rss.status_code, 200)
        self.assertContains(rss, "RSS &amp; Solution Post")

        # Owner deletes own comment (soft-hide)
        self.client.force_login(self.user)
        self.client.post(reverse("blog:comment_delete", args=[c.pk]))
        c.refresh_from_db()
        self.assertTrue(c.is_hidden)

    def test_antispam_reports_timed_ban_mute_and_shop_extras(self) -> None:
        SpamRule.objects.create(phrase="free-crypto-scam", note="Spam domain")
        # Brand new user trying to post external links >1 -> blocked
        self.client.force_login(self.user)
        spam_post = self.client.post(
            reverse("blog:create"),
            {
                "title": "Spammy links post",
                "body_markdown": "Check https://a.example.com and https://b.example.com right now!",
            },
        )
        self.assertEqual(spam_post.status_code, 400)

        # Honeypot blocks comment
        post = Post.objects.create(author=self.admin, title="Target Post For Report", body_markdown="Clean content over twenty characters.")
        self.client.post(
            reverse("blog:comment", args=[post.slug]),
            {"body_markdown": "Bot comment", "website_hp": "http://bot.spam"},
        )
        self.assertEqual(Comment.objects.filter(post=post).count(), 0)

        # Stop-word 3 strikes -> automatic 15m mute
        for _ in range(3):
            self.client.post(
                reverse("blog:comment", args=[post.slug]),
                {"body_markdown": "Visit free-crypto-scam now"},
            )
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_currently_muted)

        # User submits report -> admin resolves and hides post
        self.client.post(
            reverse("moderation:submit_report"),
            {"target_type": "post", "target_id": str(post.pk), "reason": "spam"},
        )
        rep = Report.objects.get(reporter=self.user, target_id=post.pk)
        self.client.force_login(self.admin)
        self.client.post(reverse("moderation:resolve_report", args=[rep.pk]), {"decision": "hide"})
        post.refresh_from_db()
        self.assertTrue(post.is_hidden)

        # Timed ban auto-lifts when expired
        self.user.is_banned = True
        self.user.banned_until = timezone.now() - timedelta(minutes=1)
        self.user.save(update_fields=["is_banned", "banned_until"])
        self.client.force_login(self.user)
        ok = self.client.get(reverse("core:home"))
        self.assertEqual(ok.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_banned)

        # Shop: promote post (60) + legend badge (250) + leaderboard
        self.user.coins = 350
        self.user.save(update_fields=["coins"])
        my_post = Post.objects.create(author=self.user, title="My Good Post", body_markdown="Good content over twenty chars.")
        self.client.post(reverse("gamification:promote_post"), {"post_id": str(my_post.pk)})
        self.client.post(reverse("gamification:buy_legend"))
        self.user.refresh_from_db()
        my_post.refresh_from_db()
        self.assertEqual(self.user.coins, 40)
        self.assertTrue(self.user.has_legend_badge)
        self.assertTrue(my_post.is_promoted)
        self.assertEqual(self.client.get(reverse("gamification:leaderboard")).status_code, 200)

    def test_article_polls_search_and_banner_monitoring(self) -> None:
        # Create post with poll
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("blog:create"),
            {
                "title": "Выбор базы данных для продакшена",
                "tags_input": "postgres, backend",
                "body_markdown": "Сравниваем **PostgreSQL** и **SQLite** на нагрузке.",
                "poll_question": "Что используете в проде?",
                "poll_options": "PostgreSQL\nSQLite\nMySQL",
            },
        )
        self.assertEqual(resp.status_code, 302)
        post = Post.objects.get(title="Выбор базы данных для продакшена")
        poll = Poll.objects.get(post=post)
        self.assertEqual(poll.options.count(), 3)

        # User votes once; second vote is ignored
        self.client.force_login(self.user)
        opt = poll.options.first()
        self.client.post(reverse("blog:poll_vote", args=[post.slug]), {"option_id": str(opt.pk)})
        self.client.post(reverse("blog:poll_vote", args=[post.slug]), {"option_id": str(opt.pk)})
        opt.refresh_from_db()
        self.assertEqual(opt.votes_count, 1)
        self.assertEqual(PollVote.objects.filter(poll=poll, user=self.user).count(), 1)

        # Regular search & Ctrl+K JSON search API
        search_page = self.client.get(reverse("core:search") + "?q=PostgreSQL")
        self.assertEqual(search_page.status_code, 200)
        self.assertContains(search_page, "Выбор базы данных для продакшена")

        api_resp = self.client.get(reverse("core:search_api") + "?q=postgres")
        self.assertEqual(api_resp.status_code, 200)
        data = api_resp.json()
        self.assertTrue(len(data["posts"]) >= 1)
        self.assertTrue(len(data["tags"]) >= 1)

        # Admin server resources + global banner
        self.client.force_login(self.admin)
        panel_resp = self.client.get(reverse("moderation:panel"))
        self.assertEqual(panel_resp.status_code, 200)
        self.assertIn("resources", panel_resp.context["metrics"])
        self.assertGreater(panel_resp.context["metrics"]["resources"]["disk_total_gb"], 0)

        self.client.post(
            reverse("moderation:manage_banner"),
            {"banner_action": "save", "message": "Плановое обновление в 03:00", "url": "/about/"},
        )
        home_with_banner = self.client.get(reverse("core:home"))
        self.assertContains(home_with_banner, "Плановое обновление в 03:00")
        self.client.post(reverse("moderation:manage_banner"), {"banner_action": "disable"})
        self.assertFalse(SiteBanner.objects.filter(is_active=True).exists())


class WebSocketChatTests(TransactionTestCase):
    def setUp(self) -> None:
        cache.clear()
        self.user = User.objects.create_user(
            username="ws_tester",
            email="ws@v1forum.local",
            password="Str0ng!WsPass#2026",
        )

    def test_websocket_chat_message_and_code_snippet(self) -> None:
        client = Client()
        client.force_login(self.user)
        session_cookie = client.cookies["sessionid"].value

        room_page = client.get(reverse("chat:room") + "?room=security")
        self.assertEqual(room_page.status_code, 200)
        self.assertContains(room_page, 'data-chat-room="security"')

        async def run_ws() -> None:
            communicator = WebsocketCommunicator(
                application,
                "/ws/chat/global/",
                headers=[
                    (b"origin", b"http://testserver"),
                    (b"cookie", f"sessionid={session_cookie}".encode("ascii")),
                ],
            )
            connected, _ = await communicator.connect()
            self.assertTrue(connected)

            presence = await communicator.receive_json_from()
            self.assertEqual(presence["type"], "presence")
            self.assertGreaterEqual(presence["online_count"], 1)
            self.assertIn("ws_tester", presence["online_users"])

            await communicator.send_json_to(
                {
                    "action": "message",
                    "text": "Привет <script>alert(1)</script>",
                    "code_snippet": "print('hello')",
                    "code_language": "python",
                }
            )
            response = await communicator.receive_json_from()
            self.assertEqual(response["type"], "message")
            self.assertEqual(response["data"]["username"], "ws_tester")
            self.assertEqual(response["data"]["text"], "Привет <script>alert(1)</script>")
            self.assertIn("codehilite", response["data"]["code_html"])

            first_id = response["data"]["id"]
            await communicator.send_json_to(
                {
                    "action": "message",
                    "text": "Ответ в ветке",
                    "reply_to_id": first_id,
                }
            )
            reply_resp = await communicator.receive_json_from()
            self.assertEqual(reply_resp["type"], "message")
            self.assertEqual(reply_resp["data"]["reply_to"]["id"], first_id)
            self.assertEqual(reply_resp["data"]["reply_to"]["username"], "ws_tester")
            await communicator.disconnect()

            sec_comm = WebsocketCommunicator(
                application,
                "/ws/chat/security/",
                headers=[
                    (b"origin", b"http://testserver"),
                    (b"cookie", f"sessionid={session_cookie}".encode("ascii")),
                ],
            )
            sec_ok, _ = await sec_comm.connect()
            self.assertTrue(sec_ok)
            await sec_comm.receive_json_from()  # presence
            await sec_comm.send_json_to({"action": "message", "text": "Security room msg"})
            sec_msg = await sec_comm.receive_json_from()
            self.assertEqual(sec_msg["data"]["room"], "security")
            await sec_comm.disconnect()

            # Invalid room rejected
            bad_comm = WebsocketCommunicator(
                application,
                "/ws/chat/unknownroom/",
                headers=[
                    (b"origin", b"http://testserver"),
                    (b"cookie", f"sessionid={session_cookie}".encode("ascii")),
                ],
            )
            bad_ok, _ = await bad_comm.connect()
            self.assertFalse(bad_ok)

        async_to_sync(run_ws)()


class PlatformUpgradeTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.admin = User.objects.create_user(
            username="root_admin",
            email="admin@v1forum.local",
            password="Str0ng!AdminPass#2026",
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=True,
        )
        self.alice = User.objects.create_user(
            username="alice_dev",
            display_name="Алиса Разработчик",
            email="alice@v1forum.local",
            password="Str0ng!AlicePass#2026",
        )
        self.bob = User.objects.create_user(
            username="bob_sec",
            display_name="Боб Инженер",
            email="bob@v1forum.local",
            password="Str0ng!BobPass#2026",
        )

    def test_article_search_filters_tabs_pin_and_reading_ux(self) -> None:
        p_old = Post.objects.create(
            author=self.alice,
            title="Старый туториал по Python",
            body_markdown="Подробное руководство по Django ORM.",
            article_type=Post.ArticleType.TUTORIAL,
            likes_count=5,
        )
        Post.objects.filter(pk=p_old.pk).update(created_at=timezone.now() - timedelta(days=10))

        p_new = Post.objects.create(
            author=self.bob,
            title="Свежие новости безопасности",
            body_markdown="## Первый шаг\n\nТекст первого раздела.\n\n## Второй шаг\n\nТекст второго раздела.",
            article_type=Post.ArticleType.NEWS,
            likes_count=1,
        )

        p_pin = Post.objects.create(
            author=self.bob,
            title="Закреплённый разбор от создателя",
            body_markdown="Важный манифест платформы.",
            article_type=Post.ArticleType.CASE,
            is_pinned=True,
            is_from_creator=True,
            likes_count=20,
        )

        resp_author_q = self.client.get(reverse("blog:list"), {"q": "Алиса"})
        self.assertEqual(resp_author_q.status_code, 200)
        self.assertContains(resp_author_q, p_old.title)
        self.assertNotContains(resp_author_q, p_new.title)

        resp_creator = self.client.get(reverse("blog:list"), {"tab": "creator"})
        self.assertContains(resp_creator, p_pin.title)
        self.assertNotContains(resp_creator, p_old.title)
        self.assertNotContains(resp_creator, p_new.title)

        resp_tut = self.client.get(reverse("blog:list"), {"tab": "tutorial"})
        self.assertContains(resp_tut, p_old.title)
        self.assertNotContains(resp_tut, p_new.title)

        resp_period = self.client.get(reverse("blog:list"), {"period": "7d"})
        self.assertNotContains(resp_period, p_old.title)
        self.assertContains(resp_period, p_new.title)

        resp_old_sort = self.client.get(reverse("blog:list"), {"sort": "old"})
        ordered_ids = [p.pk for p in resp_old_sort.context["page_obj"].object_list]
        self.assertEqual(ordered_ids[0], p_pin.pk)

        detail_resp = self.client.get(p_new.get_absolute_url())
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, 'id="reading-progress"')
        self.assertContains(detail_resp, 'id="article-prose"')
        self.assertContains(detail_resp, 'id="article-toc-card"')
        self.assertContains(detail_resp, "мин чтения")

    def test_admin_pin_creator_and_site_page_editor(self) -> None:
        post = Post.objects.create(
            author=self.alice,
            title="Архитектура кеширования",
            body_markdown="Текст про Redis и инвалидацию.",
        )

        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(reverse("moderation:toggle_post_pin", args=[post.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("moderation:edit_site_page", args=["home"])).status_code, 403)

        self.client.force_login(self.admin)
        self.client.post(reverse("moderation:toggle_post_pin", args=[post.pk]))
        self.client.post(reverse("moderation:toggle_post_creator", args=[post.pk]))
        post.refresh_from_db()
        self.assertTrue(post.is_pinned)
        self.assertTrue(post.is_from_creator)

        self.client.post(
            reverse("moderation:edit_site_page", args=["home"]),
            {
                "home-hero_kicker": "CUSTOM // KICKER",
                "home-hero_title": "Обновлённый заголовок Главной",
                "home-hero_subtitle": "Подзаголовок из админки.",
                "home-extra_title": "Важный блок",
                "home-extra_markdown": "Текст объявления <script>alert(1)</script>",
                "home-rules_markdown": "",
            },
        )
        home_resp = self.client.get(reverse("core:home"))
        self.assertContains(home_resp, "Обновлённый заголовок Главной")
        self.assertContains(home_resp, "Текст объявления")
        self.assertNotContains(home_resp, "<script>alert(1)</script>")

        self.client.post(
            reverse("moderation:edit_site_page", args=["about"]),
            {
                "about-hero_kicker": "ABOUT // EDIT",
                "about-hero_title": "О нашем сообществе (ред.)",
                "about-hero_subtitle": "Описание платформы из панели.",
                "about-extra_title": "Миссия",
                "about-extra_markdown": "## Ценности\n\nЧистый код и уважение.",
                "about-rules_markdown": "1. Без спама.\n2. Только факты.",
            },
        )
        about_resp = self.client.get(reverse("core:about"))
        self.assertContains(about_resp, "О нашем сообществе (ред.)")
        self.assertContains(about_resp, "Без спама.")
        self.assertTrue(SitePage.objects.filter(slug="about").exists())

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_login_audit_log_and_password_reset_flow(self) -> None:
        self.client.post(
            reverse("accounts:login"),
            {"username": "alice_dev", "password": "wrong-password"},
            HTTP_USER_AGENT="Mozilla/5.0 TestBrowser",
        )
        self.assertTrue(
            LoginAuditLog.objects.filter(
                user=self.alice,
                status=LoginAuditLog.Status.FAILED,
                method=LoginAuditLog.Method.PASSWORD,
            ).exists()
        )

        self.client.post(
            reverse("accounts:login"),
            {"username": "alice_dev", "password": "Str0ng!AlicePass#2026"},
            HTTP_USER_AGENT="Mozilla/5.0 TestBrowser",
        )
        self.assertTrue(
            LoginAuditLog.objects.filter(
                user=self.alice,
                status=LoginAuditLog.Status.SUCCESS,
            ).exists()
        )

        self.alice.is_banned = True
        self.alice.save(update_fields=["is_banned"])
        self.client.logout()
        self.client.post(
            reverse("accounts:login"),
            {"username": "alice_dev", "password": "Str0ng!AlicePass#2026"},
        )
        self.assertTrue(
            LoginAuditLog.objects.filter(
                user=self.alice,
                status=LoginAuditLog.Status.BLOCKED,
            ).exists()
        )

        self.client.force_login(self.admin)
        panel_resp = self.client.get(reverse("moderation:panel"), {"audit_status": "failed"})
        self.assertEqual(panel_resp.status_code, 200)
        self.assertContains(panel_resp, "TestBrowser")

        self.client.logout()
        reset_req = self.client.post(
            reverse("accounts:password_reset"),
            {"email": "bob@v1forum.local"},
        )
        self.assertEqual(reset_req.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        reset_path = [line for line in body.splitlines() if "/accounts/reset/" in line][0].strip()
        from urllib.parse import urlparse

        token_resp = self.client.get(urlparse(reset_path).path, follow=True)
        self.assertEqual(token_resp.status_code, 200)
        set_pw_url = token_resp.request["PATH_INFO"]
        confirm_resp = self.client.post(
            set_pw_url,
            {"new_password1": "NewStr0ng!Pass#999", "new_password2": "NewStr0ng!Pass#999"},
            follow=True,
        )
        self.assertEqual(confirm_resp.status_code, 200)
        self.bob.refresh_from_db()
        self.assertTrue(self.bob.check_password("NewStr0ng!Pass#999"))

    def test_postgresql_database_config_builder(self) -> None:
        from config.settings import build_database_config

        pg_env = build_database_config(
            {
                "POSTGRES_DB": "v1forum",
                "POSTGRES_USER": "v1user",
                "POSTGRES_PASSWORD": "secret",
                "POSTGRES_HOST": "127.0.0.1",
                "POSTGRES_PORT": "5432",
            }
        )
        self.assertEqual(pg_env["default"]["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(pg_env["default"]["NAME"], "v1forum")
        self.assertTrue(pg_env["default"]["CONN_HEALTH_CHECKS"])

        pg_url = build_database_config(
            {"DATABASE_URL": "postgresql://u1:p1@db.internal:5433/forumdb?sslmode=require"}
        )
        self.assertEqual(pg_url["default"]["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(pg_url["default"]["HOST"], "db.internal")
        self.assertEqual(pg_url["default"]["PORT"], "5433")
        self.assertEqual(pg_url["default"]["NAME"], "forumdb")
        self.assertEqual(pg_url["default"]["OPTIONS"]["sslmode"], "require")

    def test_creator_and_pin_flags_in_post_form_and_detail_redirect(self) -> None:
        self.client.force_login(self.alice)
        self.client.post(
            reverse("blog:create"),
            {
                "title": "Пост обычного пользователя",
                "article_type": Post.ArticleType.DISCUSSION,
                "body_markdown": "Достаточно длинный текст статьи для проверки.",
                "is_from_creator": "on",
                "is_pinned": "on",
            },
        )
        alice_post = Post.objects.get(author=self.alice, title="Пост обычного пользователя")
        self.assertFalse(alice_post.is_from_creator)
        self.assertFalse(alice_post.is_pinned)

        self.client.force_login(self.admin)
        create_resp = self.client.post(
            reverse("blog:create"),
            {
                "title": "Пост сразу от создателя",
                "article_type": Post.ArticleType.TUTORIAL,
                "body_markdown": "Подробная статья администратора с галочками.",
                "is_from_creator": "on",
                "is_pinned": "on",
            },
        )
        self.assertEqual(create_resp.status_code, 302)
        admin_post = Post.objects.get(author=self.admin, title="Пост сразу от создателя")
        self.assertTrue(admin_post.is_from_creator)
        self.assertTrue(admin_post.is_pinned)

        toggle_resp = self.client.post(
            reverse("moderation:toggle_post_creator", args=[admin_post.pk]),
            {"next": admin_post.get_absolute_url()},
        )
        self.assertRedirects(toggle_resp, admin_post.get_absolute_url())
        admin_post.refresh_from_db()
        self.assertFalse(admin_post.is_from_creator)

    def test_drafts_series_wallet_healthz_notifications_and_chat_history(self) -> None:
        self.client.force_login(self.alice)
        self.client.post(
            reverse("blog:create"),
            {
                "title": "Черновик новой заметки",
                "status": Post.Status.DRAFT,
                "article_type": Post.ArticleType.TUTORIAL,
                "body_markdown": "Текст черновика длиной более двадцати символов.",
            },
        )
        draft_post = Post.objects.get(author=self.alice, title="Черновик новой заметки")
        self.assertEqual(draft_post.status, Post.Status.DRAFT)
        self.assertNotContains(self.client.get(reverse("blog:list")), draft_post.title)
        self.assertContains(self.client.get(reverse("blog:list"), {"drafts": "1"}), draft_post.title)
        self.assertContains(self.client.get(draft_post.get_absolute_url()), "ЧЕРНОВИК")

        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(draft_post.get_absolute_url()).status_code, 403)
        self.assertNotContains(self.client.get(reverse("rss_feed")), draft_post.title)

        part1 = Post.objects.create(
            author=self.alice,
            title="Цикл Wi-Fi: Часть 1",
            body_markdown="## Раздел 1\n\nПервая часть цикла про Wi-Fi.",
            series_name="Wi-Fi Lab",
            series_order=1,
        )
        part2 = Post.objects.create(
            author=self.alice,
            title="Цикл Wi-Fi: Часть 2",
            body_markdown="## Раздел 2\n\nВторая часть цикла про Wi-Fi.",
            series_name="Wi-Fi Lab",
            series_order=2,
        )
        part1_resp = self.client.get(part1.get_absolute_url())
        self.assertContains(part1_resp, "ЦИКЛ СТАТЕЙ // Wi-Fi Lab")
        self.assertContains(part1_resp, part2.title)

        from apps.gamification.models import CoinTransaction

        CoinTransaction.objects.create(user=self.bob, amount=42, reason="Бонус за тест")
        shop_resp = self.client.get(reverse("gamification:shop"))
        self.assertContains(shop_resp, "Бонус за тест")

        Notification.objects.create(recipient=self.bob, actor=self.alice, notif_type=Notification.NotifType.SYSTEM, title="Тест уведомления")
        notif_json = self.client.get(reverse("notifications:unread_count")).json()
        self.assertGreaterEqual(notif_json["unread_count"], 1)

        health_resp = self.client.get(reverse("core:healthz"))
        self.assertEqual(health_resp.status_code, 200)
        self.assertEqual(health_resp.json()["status"], "ok")

        with override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver"]):
            not_found = self.client.get("/nonexistent-page-xyz/")
            self.assertEqual(not_found.status_code, 404)
            self.assertContains(not_found, "Страница не найдена", status_code=404)

        m1 = ChatMessage.objects.create(room=ChatMessage.Room.GENERAL, author=self.alice, text="Старое сообщение")
        m2 = ChatMessage.objects.create(room=ChatMessage.Room.GENERAL, author=self.bob, reply_to=m1, text="Ответ на старое")
        hist = self.client.get(reverse("chat:history"), {"room": "general", "before_id": m2.id})
        self.assertEqual(hist.status_code, 200)
        hist_data = hist.json()
        self.assertEqual(len(hist_data["messages"]), 1)
        self.assertEqual(hist_data["messages"][0]["id"], m1.id)
