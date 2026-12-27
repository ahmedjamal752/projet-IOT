import os
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from sensors.models import Operateur


class Command(BaseCommand):
    help = (
        "Crée ou répare les 4 acteurs Cold Chain : admin (Administrateur) + "
        "tech, manager, ceo (opérateurs uniques) avec mots de passe hachés "
        "(local & PythonAnywhere)."
    )

    def handle(self, *args, **options):
        # 1. Acteur Administrateur (is_staff + is_superuser, sans profil Operateur)
        admin_pwd = os.getenv("ADMIN_PASSWORD", "admin1234")
        admin_user, admin_created = User.objects.get_or_create(
            username="admin",
            defaults={
                "first_name": "Administrateur",
                "last_name": "Système",
                "email": "admin@coldchain.local",
                "is_active": True,
                "is_staff": True,
                "is_superuser": True,
            },
        )
        admin_user.first_name = "Administrateur"
        admin_user.last_name = "Système"
        admin_user.email = "admin@coldchain.local"
        admin_user.is_active = True
        admin_user.is_staff = True
        admin_user.is_superuser = True
        admin_user.set_password(admin_pwd)
        admin_user.save()
        Operateur.objects.filter(user=admin_user).delete()
        self.stdout.write(
            self.style.SUCCESS(
                f"[OK] {'Créé' if admin_created else 'Mis à jour'} : "
                f"{admin_user.username} / {admin_pwd} -> Administrateur (is_staff/is_superuser)"
            )
        )

        # 2. Les 3 opérateurs uniques Cold Chain (TECH, MANAGER, CEO)
        accounts = [
            (
                "tech",
                "Ahmed",
                "Technicien",
                "tech@coldchain.local",
                os.getenv("TECH_PASSWORD", "tech1234"),
                Operateur.Role.TECH,
                "+212600000001",
                "fictif_token_tech",
                "100001",
            ),
            (
                "manager",
                "Karim",
                "Manager",
                "manager@coldchain.local",
                os.getenv("MANAGER_PASSWORD", "manager1234"),
                Operateur.Role.MANAGER,
                "+212600000002",
                "fictif_token_manager",
                "100002",
            ),
            (
                "ceo",
                "Salma",
                "CEO",
                "ceo@coldchain.local",
                os.getenv("CEO_PASSWORD", "ceo1234"),
                Operateur.Role.CEO,
                "+212600000003",
                "fictif_token_ceo",
                "100003",
            ),
        ]

        for username, first, last, email, password, role, tel, tok, cid in accounts:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "first_name": first,
                    "last_name": last,
                    "email": email,
                    "is_active": True,
                    "is_staff": False,
                    "is_superuser": False,
                },
            )
            user.first_name = first
            user.last_name = last
            user.email = email
            user.is_active = True
            user.is_staff = False
            user.is_superuser = False
            user.set_password(password)
            user.save()

            # Assure l'unicité proprement si un ancien profil portait déjà ce rôle
            Operateur.objects.filter(role=role).exclude(user=user).delete()
            op, _ = Operateur.objects.update_or_create(
                user=user,
                defaults={
                    "role": role,
                    "telephone": tel,
                    "token_telegram": tok,
                    "chat_id_telegram": cid,
                },
            )
            action = "Créé" if created else "Mis à jour"
            self.stdout.write(
                self.style.SUCCESS(
                    f"[OK] {action} : {user.username} / {password} -> {op.role} ({op.get_role_display()})"
                )
            )
