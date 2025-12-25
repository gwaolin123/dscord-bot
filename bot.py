import discord
from discord.ext import commands
from discord import app_commands
import json
import os
from datetime import datetime, timezone, timedelta
import asyncio

# ---------------- CONFIG ----------------
TOKEN = "MTQ1MjExNzgyODAwNTI2OTU1NA.GnCl-e.Nd5sWZwzgJOcldO6xUaIjKZj3LyfgyraJ2Uujw"        # <- Replace with your bot token
OWNER_ID = 1448961087276847324        # <- Replace with your Discord user ID
MIN_ACCOUNT_AGE_DAYS = 2             # Ignore accounts younger than 2 days
COMMAND_CHANNEL_NAME = "commands"    # Only this channel can use stats/leaderboard/ping
VERIFY_CHANNEL_NAME = "verify"       # Only this channel can use /verify
VERIFY_ROLE_NAME = "Verified"
DATA_FILE = "invites.json"

# ---------------- INTENTS ----------------
intents = discord.Intents.default()
intents.members = True  # Needed for member join/leave events

bot = commands.Bot(command_prefix="!", intents=intents)

# ---------------- DATA ----------------
invite_uses = {}      # invite_code -> uses
user_invites = {}     # user_id -> invite count
member_inviter = {}   # member_id -> inviter_id

# ---------------- SAVE / LOAD ----------------
def save_data():
    with open(DATA_FILE, "w") as f:
        json.dump({"user_invites": user_invites, "member_inviter": member_inviter}, f, indent=4)

def load_data():
    global user_invites, member_inviter
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            data = json.load(f)
            user_invites = {int(k): v for k, v in data.get("user_invites", {}).items()}
            member_inviter = {int(k): v for k, v in data.get("member_inviter", {}).items()}

# ---------------- HELPER ----------------
def in_commands_channel(interaction: discord.Interaction):
    return interaction.channel.name == COMMAND_CHANNEL_NAME

def in_verify_channel(interaction: discord.Interaction):
    return interaction.channel.name == VERIFY_CHANNEL_NAME

# ---------------- INVITE TRACKING ----------------
@bot.event
async def on_member_join(member):
    now = datetime.now(timezone.utc)
    account_age = now - member.created_at
    if account_age < timedelta(days=MIN_ACCOUNT_AGE_DAYS):
        print(f"⚠️ Ignored new account: {member} ({account_age.days} days old)")
        return

    try:
        invites = await member.guild.invites()
        for inv in invites:
            old = invite_uses.get(inv.code, 0)
            if inv.uses > old:
                if inv.inviter:
                    uid = inv.inviter.id
                    user_invites[uid] = user_invites.get(uid, 0) + 1
                    member_inviter[member.id] = uid
                    save_data()
            invite_uses[inv.code] = inv.uses
    except discord.Forbidden:
        pass

@bot.event
async def on_member_remove(member):
    inviter_id = member_inviter.get(member.id)
    if inviter_id:
        user_invites[inviter_id] = max(user_invites.get(inviter_id, 0) - 1, 0)
        member_inviter.pop(member.id)
        save_data()

# ---------------- SLASH COMMANDS ----------------
@bot.tree.command(name="verify", description="Verify yourself")
async def verify(interaction: discord.Interaction):
    if interaction.channel.name != VERIFY_CHANNEL_NAME:
        await interaction.response.send_message(
            f"❌ You can only use this command in #{VERIFY_CHANNEL_NAME}",
            ephemeral=True
        )
        return

    try:
        role = discord.utils.get(interaction.guild.roles, name=VERIFY_ROLE_NAME)
        if not role:
            role = await interaction.guild.create_role(name=VERIFY_ROLE_NAME)

        if role not in interaction.user.roles:
            await interaction.user.add_roles(role)

        await interaction.response.send_message("✅ You are verified!", ephemeral=True)

    except discord.Forbidden:
        await interaction.response.send_message(
            "❌ I don't have permission to add roles or create the Verified role.",
            ephemeral=True
        )
    except Exception as e:
        await interaction.response.send_message(
            f"❌ Something went wrong: {e}",
            ephemeral=True
        )

@bot.tree.command(name="stats", description="See your invite count")
async def stats(interaction: discord.Interaction):
    if not in_commands_channel(interaction):
        await interaction.response.send_message(
            f"❌ Use this command in #{COMMAND_CHANNEL_NAME}",
            ephemeral=True
        )
        return

    count = user_invites.get(interaction.user.id, 0)
    await interaction.response.send_message(
        f"📊 You have **{count}** invites.",
        ephemeral=True
    )

@bot.command()
async def poll(ctx, question: str, option1: str, option2: str):
    # Create an embed message with the poll question and options
    embed = discord.Embed(title=question, description=f"1️⃣ {option1}\n2️⃣ {option2}")
    message = await ctx.send(embed=embed)

    # Add reactions for the options
    await message.add_reaction('1️⃣')
    await message.add_reaction('2️⃣')

    # Wait for reactions (optionally add timeout)
    def check(reaction, user):
        return user != bot.user and str(reaction.emoji) in ['1️⃣', '2️⃣'] and reaction.message.id == message.id

    # Collect reactions for a set amount of time (e.g., 60 seconds)
    try:
        reaction, user = await bot.wait_for('reaction_add', check=check, timeout=60.0)
        await ctx.send(f"Poll closed! {user.name} voted.")
    except asyncio.TimeoutError:
        await ctx.send("Poll has ended!")

    # Optionally, you can count the votes
    reactions = message.reactions
    option1_votes = reactions[0].count - 1  # Exclude bot's reaction
    option2_votes = reactions[1].count - 1

    await ctx.send(f"Results: \n{option1}: {option1_votes} votes\n{option2}: {option2_votes} votes")

@bot.tree.command(name="leaderboard", description="Top 50 inviters")
async def leaderboard(interaction: discord.Interaction):
    if not in_commands_channel(interaction):
        await interaction.response.send_message(
            f"❌ Use this command in #{COMMAND_CHANNEL_NAME}",
            ephemeral=True
        )
        return

    if not user_invites:
        await interaction.response.send_message("No invites yet.", ephemeral=True)
        return

    top = sorted(user_invites.items(), key=lambda x: x[1], reverse=True)[:50]

    msg = ["🏆 **Top 50 Inviters**"]
    for i, (uid, count) in enumerate(top, start=1):
        member = interaction.guild.get_member(uid)
        name = member.display_name if member else f"User {uid}"
        msg.append(f"**{i}.** {name} — **{count}**")

    await interaction.response.send_message("\n".join(msg), ephemeral=True)

@bot.tree.command(name="ping", description="Owner-only message sender")
@app_commands.describe(
    channel="The channel to send the message to",
    message="The message to send"
)
async def ping(interaction: discord.Interaction, channel: discord.TextChannel, message: str):
    if interaction.user.id != OWNER_ID:
        await interaction.response.send_message("❌ You are not allowed to use this.", ephemeral=True)
        return

    if not in_commands_channel(interaction):
        await interaction.response.send_message(
            f"❌ Use this command in #{COMMAND_CHANNEL_NAME}",
            ephemeral=True
        )
        return

    await interaction.response.send_message(f"✅ Attempting to send message to {channel.mention}...", ephemeral=True)
    try:
        await channel.send(message)
    except discord.Forbidden:
        await interaction.followup.send(f"❌ I do not have permission to send messages in {channel.mention}.", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"❌ Failed to send message: {e}", ephemeral=True)


@bot.tree.command(name="poll", description="Create a poll with two options")
@app_commands.describe(
    question="The poll question",
    option1="First option",
    option2="Second option"
)
async def poll(interaction: discord.Interaction, question: str, option1: str, option2: str):
    if interaction.user.id != OWNER_ID:
        await interaction.response.send_message("❌ You are not allowed to use this.", ephemeral=True)
        return

    await interaction.response.defer()

    try:
        embed = discord.Embed(title=question, description=f"1️⃣ {option1}\n2️⃣ {option2}")
        message = await interaction.channel.send(embed=embed)

        await message.add_reaction('1️⃣')
        await message.add_reaction('2️⃣')

        def check(reaction, user):
            return user != bot.user and str(reaction.emoji) in ['1️⃣', '2️⃣'] and reaction.message.id == message.id

        try:
            reaction, user = await bot.wait_for('reaction_add', check=check, timeout=60.0)
            await interaction.followup.send(f"Poll closed! {user.name} voted.", ephemeral=True)
        except asyncio.TimeoutError:
            await interaction.followup.send("Poll has ended!", ephemeral=True)

        reactions = message.reactions
        option1_votes = reactions[0].count - 1
        option2_votes = reactions[1].count - 1

        await interaction.followup.send(f"Results: \n{option1}: {option1_votes} votes\n{option2}: {option2_votes} votes", ephemeral=True)
    except discord.Forbidden:
        await interaction.followup.send("❌ I don't have permission to send messages in this channel.", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"❌ An error occurred: {e}", ephemeral=True)

# ---------------- READY ----------------2
@bot.event
async def on_ready():
    load_data()
    print(f"✅ Logged in as {bot.user}")

    # populate invite_uses
    for guild in bot.guilds:
        try:
            invites = await guild.invites()
            for inv in invites:
                invite_uses[inv.code] = inv.uses
        except discord.Forbidden:
            pass

    await bot.tree.sync()
    print("✅ Slash commands synced!")

# ---------------- RUN ----------------
bot.run(TOKEN)