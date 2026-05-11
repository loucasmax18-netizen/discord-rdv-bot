import discord
from discord.ext import commands, tasks
import json
import os
from datetime import datetime, timedelta
import asyncio

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix="/", intents=intents)

# Charger la base de données
DATA_FILE = "data.json"

def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    return {"slots": {}, "appointments": [], "summons": [], "reminders_sent": []}

def save_data(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)

data = load_data()

# Déterminer le rôle admin
def get_admin_role():
    return os.getenv("ADMIN_ROLE", "Admin")

def is_admin(interaction: discord.Interaction):
    user = interaction.user
    if user.guild_permissions.administrator:
        return True
    admin_role_name = get_admin_role()
    return discord.utils.get(user.roles, name=admin_role_name) is not None

@bot.event
async def on_ready():
    print(f"✅ Bot connecté en tant que {bot.user}")
    try:
        synced = await bot.tree.sync()
        print(f"✅ {len(synced)} commandes slash synchronisées")
    except Exception as e:
        print(f"❌ Erreur synchronisation : {e}")
    
    check_reminders.start()

# ==================== COMMANDES ADMIN ====================

@bot.tree.command(name="panel-rdv", description="Affiche le panel de prise de RDV dans un salon")
async def panel_rdv(interaction: discord.Interaction):
    if not is_admin(interaction):
        await interaction.response.send_message("❌ Vous n'avez pas la permission.", ephemeral=True)
        return
    
    embed = discord.Embed(
        title="📅 Système de prise de RDV",
        description="Cliquez sur le bouton ci-dessous pour prendre un rendez-vous",
        color=discord.Color.blue()
    )
    
    view = PanelView()
    await interaction.response.send_message(embed=embed, view=view)

class PanelView(discord.ui.View):
    @discord.ui.button(label="📅 Prendre un RDV", style=discord.ButtonStyle.primary)
    async def book_appointment(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(AppointmentModal())

class AppointmentModal(discord.ui.Modal):
    def __init__(self):
        super().__init__(title="Prendre un rendez-vous")
        
        self.staff = discord.ui.TextInput(label="Choisir un staff", placeholder="Nom du staff")
        self.date = discord.ui.TextInput(label="Date du RDV (DD/MM/YYYY)", placeholder="15/06/2025")
        self.heure = discord.ui.TextInput(label="Heure (HHhMM)", placeholder="14h30")
        self.motif = discord.ui.TextInput(label="Motif du RDV", placeholder="Raison de votre visite")
        
        self.add_item(self.staff)
        self.add_item(self.date)
        self.add_item(self.heure)
        self.add_item(self.motif)
    
    async def on_submit(self, interaction: discord.Interaction):
        data_dict = load_data()
        
        appointment = {
            "user_id": interaction.user.id,
            "username": interaction.user.name,
            "staff": self.staff.value,
            "date": self.date.value,
            "heure": self.heure.value,
            "motif": self.motif.value,
            "confirmed": True,
            "timestamp": datetime.now().isoformat()
        }
        data_dict["appointments"].append(appointment)
        save_data(data_dict)
        
        embed = discord.Embed(
            title="✅ RDV confirmé",
            description=f"Votre rendez-vous a été confirmé",
            color=discord.Color.green()
        )
        embed.add_field(name="Staff", value=self.staff.value, inline=False)
        embed.add_field(name="Date", value=self.date.value, inline=False)
        embed.add_field(name="Heure", value=self.heure.value, inline=False)
        embed.add_field(name="Motif", value=self.motif.value, inline=False)
        embed.set_footer(text="Rappel envoyé 1h avant votre RDV")
        
        await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="creneau-ajouter", description="Ouvre un nouveau créneau (avec, date, heure)")
@discord.app_commands.describe(
    staff="Nom du staff",
    date="Date (DD/MM/YYYY)",
    heure="Heure (HHhMM ou HH:MM)"
)
async def creneau_ajouter(interaction: discord.Interaction, staff: str, date: str, heure: str):
    if not is_admin(interaction):
        await interaction.response.send_message("❌ Vous n'avez pas la permission.", ephemeral=True)
        return
    
    try:
        datetime.strptime(date, "%d/%m/%Y")
        heure_format = heure.replace("h", ":") if "h" in heure else heure
        datetime.strptime(heure_format, "%H:%M")
        
        data_dict = load_data()
        slot_key = f"{staff}_{date}_{heure}"
        
        data_dict["slots"][slot_key] = {
            "staff": staff,
            "date": date,
            "heure": heure,
            "status": "open",
            "booked": False
        }
        save_data(data_dict)
        
        embed = discord.Embed(
            title="✅ Créneau ajouté",
            description=f"**Staff :** {staff}\n**Date :** {date}\n**Heure :** {heure}",
            color=discord.Color.green()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
    except ValueError:
        await interaction.response.send_message(
            "❌ Format invalide. Utilisez : `DD/MM/YYYY` pour la date et `HHhMM` ou `HH:MM` pour l'heure",
            ephemeral=True
        )

@bot.tree.command(name="creneau-fermer", description="Ferme un créneau (le rend indisponible)")
@discord.app_commands.describe(staff="Nom du staff", date="Date (DD/MM/YYYY)", heure="Heure (HHhMM)")
async def creneau_fermer(interaction: discord.Interaction, staff: str, date: str, heure: str):
    if not is_admin(interaction):
        await interaction.response.send_message("❌ Vous n'avez pas la permission.", ephemeral=True)
        return
    
    data_dict = load_data()
    slot_key = f"{staff}_{date}_{heure}"
    
    if slot_key in data_dict["slots"]:
        data_dict["slots"][slot_key]["status"] = "closed"
        save_data(data_dict)
        await interaction.response.send_message(f"✅ Créneau fermé : {staff} - {date} {heure}", ephemeral=True)
    else:
        await interaction.response.send_message(f"❌ Créneau non trouvé.", ephemeral=True)

@bot.tree.command(name="creneau-ouvrir", description="Réouvre un créneau fermé")
@discord.app_commands.describe(staff="Nom du staff", date="Date (DD/MM/YYYY)", heure="Heure (HHhMM)")
async def creneau_ouvrir(interaction: discord.Interaction, staff: str, date: str, heure: str):
    if not is_admin(interaction):
        await interaction.response.send_message("❌ Vous n'avez pas la permission.", ephemeral=True)
        return
    
    data_dict = load_data()
    slot_key = f"{staff}_{date}_{heure}"
    
    if slot_key in data_dict["slots"]:
        data_dict["slots"][slot_key]["status"] = "open"
        save_data(data_dict)
        await interaction.response.send_message(f"✅ Créneau réouvert : {staff} - {date} {heure}", ephemeral=True)
    else:
        await interaction.response.send_message(f"❌ Créneau non trouvé.", ephemeral=True)

@bot.tree.command(name="creneaux-liste", description="Liste tous les créneaux et leur statut")
async def creneaux_liste(interaction: discord.Interaction):
    if not is_admin(interaction):
        await interaction.response.send_message("❌ Vous n'avez pas la permission.", ephemeral=True)
        return
    
    data_dict = load_data()
    
    if not data_dict["slots"]:
        await interaction.response.send_message("❌ Aucun créneau disponible.", ephemeral=True)
        return
    
    embed = discord.Embed(title="📋 Créneaux disponibles", color=discord.Color.blue())
    
    for slot_key, slot_info in data_dict["slots"].items():
        status = "🟢 Ouvert" if slot_info["status"] == "open" else "🔴 Fermé"
        booked = "✅ Réservé" if slot_info["booked"] else "❌ Libre"
        embed.add_field(
            name=f"{slot_info['staff']} - {slot_info['date']} {slot_info['heure']}",
            value=f"{status} | {booked}",
            inline=False
        )
    
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="rdv-liste", description="Liste tous les rendez-vous confirmés")
async def rdv_liste(interaction: discord.Interaction):
    if not is_admin(interaction):
        await interaction.response.send_message("❌ Vous n'avez pas la permission.", ephemeral=True)
        return
    
    data_dict = load_data()
    
    if not data_dict["appointments"]:
        await interaction.response.send_message("❌ Aucun RDV confirmé.", ephemeral=True)
        return
    
    embed = discord.Embed(title="📅 RDV confirmés", color=discord.Color.green())
    
    for appt in data_dict["appointments"]:
        embed.add_field(
            name=f"{appt['username']} - {appt['date']} {appt['heure']}",
            value=f"**Staff :** {appt['staff']}\n**Motif :** {appt['motif']}",
            inline=False
        )
    
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="convoquer", description="Convoquer un membre (ouvre un formulaire)")
@discord.app_commands.describe(membre="Le membre à convoquer")
async def convoquer(interaction: discord.Interaction, membre: discord.User):
    if not is_admin(interaction):
        await interaction.response.send_message("❌ Vous n'avez pas la permission.", ephemeral=True)
        return
    
    modal = ConvocationModal(target_user=membre)
    await interaction.response.send_modal(modal)

class ConvocationModal(discord.ui.Modal):
    def __init__(self, target_user):
        super().__init__(title="Créer une convocation")
        self.target_user = target_user
        
        self.date = discord.ui.TextInput(label="Date (DD/MM/YYYY)", placeholder="15/06/2025")
        self.heure = discord.ui.TextInput(label="Heure (HHhMM)", placeholder="14h30")
        self.motif = discord.ui.TextInput(label="Motif", placeholder="Réunion importante")
        self.lieu = discord.ui.TextInput(label="Lieu", placeholder="Salle de réunion")
        
        self.add_item(self.date)
        self.add_item(self.heure)
        self.add_item(self.motif)
        self.add_item(self.lieu)
    
    async def on_submit(self, interaction: discord.Interaction):
        data_dict = load_data()
        
        summon = {
            "user_id": self.target_user.id,
            "username": self.target_user.name,
            "date": self.date.value,
            "heure": self.heure.value,
            "motif": self.motif.value,
            "lieu": self.lieu.value,
            "id": len(data_dict["summons"]) + 1,
            "timestamp": datetime.now().isoformat()
        }
        data_dict["summons"].append(summon)
        save_data(data_dict)
        
        embed = discord.Embed(
            title="📬 Convocation",
            description=f"Vous êtes convoqué par un administrateur",
            color=discord.Color.orange()
        )
        embed.add_field(name="Date", value=summon["date"], inline=False)
        embed.add_field(name="Heure", value=summon["heure"], inline=False)
        embed.add_field(name="Motif", value=summon["motif"], inline=False)
        embed.add_field(name="Lieu", value=summon["lieu"], inline=False)
        
        try:
            await self.target_user.send(embed=embed)
        except discord.Forbidden:
            await interaction.response.send_message(
                f"⚠️ Impossible d'envoyer un MP à {self.target_user.mention}. Les MPs sont peut-être désactivés.",
                ephemeral=True
            )
            return
        
        await interaction.response.send_message(f"✅ Convocation envoyée à {self.target_user.mention}", ephemeral=True)

@bot.tree.command(name="convocations-liste", description="Voir les convocations en attente")
async def convocations_liste(interaction: discord.Interaction):
    if not is_admin(interaction):
        await interaction.response.send_message("❌ Vous n'avez pas la permission.", ephemeral=True)
        return
    
    data_dict = load_data()
    
    if not data_dict["summons"]:
        await interaction.response.send_message("❌ Aucune convocation en attente.", ephemeral=True)
        return
    
    embed = discord.Embed(title="📬 Convocations en attente", color=discord.Color.orange())
    
    for summon in data_dict["summons"]:
        embed.add_field(
            name=f"ID: {summon['id']} - {summon['username']}",
            value=f"**Date :** {summon['date']} {summon['heure']}\n**Motif :** {summon['motif']}\n**Lieu :** {summon['lieu']}",
            inline=False
        )
    
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="convocation-annuler", description="Annuler une convocation par son ID")
@discord.app_commands.describe(convocation_id="L'ID de la convocation à annuler")
async def convocation_annuler(interaction: discord.Interaction, convocation_id: int):
    if not is_admin(interaction):
        await interaction.response.send_message("❌ Vous n'avez pas la permission.", ephemeral=True)
        return
    
    data_dict = load_data()
    
    for i, summon in enumerate(data_dict["summons"]):
        if summon["id"] == convocation_id:
            removed_summon = data_dict["summons"].pop(i)
            save_data(data_dict)
            await interaction.response.send_message(
                f"✅ Convocation #{convocation_id} annulée pour {removed_summon['username']}",
                ephemeral=True
            )
            return
    
    await interaction.response.send_message(f"❌ Convocation #{convocation_id} non trouvée.", ephemeral=True)

# ==================== TÂCHE AUTOMATIQUE DE RAPPELS ====================

@tasks.loop(minutes=1)
async def check_reminders():
    """Vérifier et envoyer les rappels 1h avant les RDV"""
    data_dict = load_data()
    now = datetime.now()
    
    for appointment in data_dict["appointments"]:
        try:
            appt_datetime = datetime.strptime(
                f"{appointment['date']} {appointment['heure'].replace('h', ':')}",
                "%d/%m/%Y %H:%M"
            )
            
            # Vérifier si c'est 1h avant le RDV
            if (appt_datetime - now).total_seconds() <= 3600 and (appt_datetime - now).total_seconds() > 0:
                reminder_key = f"{appointment['user_id']}_{appointment['date']}_{appointment['heure']}"
                
                if reminder_key not in data_dict["reminders_sent"]:
                    user = await bot.fetch_user(appointment['user_id'])
                    
                    embed = discord.Embed(
                        title="⏰ Rappel RDV",
                        description="Votre rendez-vous est dans 1 heure !",
                        color=discord.Color.gold()
                    )
                    embed.add_field(name="Staff", value=appointment['staff'], inline=False)
                    embed.add_field(name="Heure", value=appointment['heure'], inline=False)
                    embed.add_field(name="Motif", value=appointment['motif'], inline=False)
                    
                    try:
                        await user.send(embed=embed)
                        data_dict["reminders_sent"].append(reminder_key)
                        save_data(data_dict)
                    except discord.Forbidden:
                        pass
        except (ValueError, discord.NotFound):
            pass

# ==================== DÉMARRER LE BOT ====================

TOKEN = os.getenv("DISCORD_TOKEN")

if TOKEN:
    bot.run(TOKEN)
else:
    print("❌ Erreur : DISCORD_TOKEN n'est pas défini dans les variables d'environnement")