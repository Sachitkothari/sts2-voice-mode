using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Threading.Tasks;
using Godot;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.MonsterMoves.Intents;
using MegaCrit.Sts2.Core.Context;
using MegaCrit.Sts2.Core.Runs;
using Sts2Agent.Utilities;

namespace Sts2Agent.Contexts;

public class CombatHandler : IContextHandler
{
    public ContextType Type => ContextType.Combat;

    public Dictionary<string, object>? SerializeState(ContextInfo ctx)
    {
        var combatState = ctx.CombatState;
        if (combatState == null) return null;

        var player = LocalContext.GetMe(ctx.RunState.Players);
        var pcs = player.PlayerCombatState;
        var result = new Dictionary<string, object>
        {
            ["round"] = combatState.RoundNumber,
            ["currentSide"] = combatState.CurrentSide.ToString()
        };

        if (pcs != null)
        {
            result["energy"] = pcs.Energy;
            result["stars"] = pcs.Stars;
            result["hand"] = pcs.Hand.Cards
                .Select((c, i) => SerializeCardInHand(c, i))
                .ToList();
            result["drawPileCount"] = pcs.DrawPile.Cards.Count;
            result["discardPileCount"] = pcs.DiscardPile.Cards.Count;
            result["exhaustPileCount"] = pcs.ExhaustPile.Cards.Count;

            var orbQueue = pcs.OrbQueue;
            if (orbQueue != null && orbQueue.Capacity > 0)
            {
                result["orbSlots"] = orbQueue.Capacity;
                result["orbs"] = orbQueue.Orbs.Select((orb, i) => new Dictionary<string, object>
                {
                    ["index"] = i,
                    ["name"] = TextHelper.SafeLocString(() => orb.Title),
                    ["passiveValue"] = orb.PassiveVal,
                    ["evokeValue"] = orb.EvokeVal
                }).ToList();
            }
        }

        var playerCreature = player.Creature;
        result["playerBlock"] = playerCreature.Block;
        result["playerPowers"] = SerializePowers(playerCreature.Powers);

        result["enemies"] = combatState.Enemies
            .Where(e => e.IsAlive)
            .Select((e, i) => SerializeEnemy(e, i, combatState))
            .ToList();

        // Other players (co-op). "index" is what play_card/use_potion accept as allyIndex.
        result["allies"] = OtherPlayers(combatState, playerCreature)
            .Select((c, i) => new Dictionary<string, object>
            {
                ["index"] = i,
                ["name"] = c.Name,
                ["hp"] = c.CurrentHp,
                ["maxHp"] = c.MaxHp,
                ["block"] = c.Block
            })
            .ToList();

        // Companions (allied creatures that aren't the local player)
        var companions = combatState.Allies
            .Where(c => c.IsAlive && c != playerCreature)
            .Select(c =>
            {
                var comp = new Dictionary<string, object>
                {
                    ["name"] = c.Name,
                    ["hp"] = c.CurrentHp,
                    ["maxHp"] = c.MaxHp,
                    ["block"] = c.Block
                };
                if (c.Powers.Count > 0)
                    comp["powers"] = SerializePowers(c.Powers);
                return comp;
            })
            .ToList();
        if (companions.Count > 0)
            result["companions"] = companions;

        return result;
    }

    public List<Dictionary<string, object>> GetCommands(ContextInfo ctx)
    {
        var commands = new List<Dictionary<string, object>>();
        var cm = CombatManager.Instance;
        if (cm == null || !(MegaCrit.Sts2.Core.Runs.RunManager.Instance.ActionQueueSynchronizer.CombatState == MegaCrit.Sts2.Core.Entities.Multiplayer.ActionSynchronizerCombatState.PlayPhase) || cm.PlayerActionsDisabled) return commands;

        var player = LocalContext.GetMe(ctx.RunState.Players);
        var pcs = player.PlayerCombatState;
        if (pcs == null) return commands;

        for (int i = 0; i < pcs.Hand.Cards.Count; i++)
        {
            var card = pcs.Hand.Cards[i];
            if (card.CanPlay())
            {
                commands.Add(new Dictionary<string, object>
                {
                    ["type"] = "play_card",
                    ["cardIndex"] = i,
                    ["card"] = card.Title.ToString(),
                    ["requiresTarget"] = card.TargetType is TargetType.AnyEnemy or TargetType.AnyAlly
                });
            }
        }

        commands.Add(new Dictionary<string, object> { ["type"] = "end_turn" });

        for (int i = 0; i < player.PotionSlots.Count; i++)
        {
            var potion = player.PotionSlots[i];
            if (potion != null)
            {
                commands.Add(new Dictionary<string, object>
                {
                    ["type"] = "use_potion",
                    ["slot"] = i,
                    ["potion"] = TextHelper.SafeLocString(() => potion.Title)
                });
            }
        }

        return commands;
    }

    public async Task<string>? TryExecute(string actionType, JsonElement root, ContextInfo ctx)
    {
        return actionType switch
        {
            "play_card" => await PlayCard(root, ctx),
            "end_turn" => EndTurn(ctx),
            "use_potion" => UsePotion(root, ctx),
            _ => null
        };
    }

    private async Task<string> PlayCard(JsonElement root, ContextInfo ctx)
    {
        var cm = CombatManager.Instance;
        if (cm == null) return ActionResult.Error("Not in combat");
        if (cm.IsOverOrEnding) return ActionResult.Error("Combat is ending");
        if (!(MegaCrit.Sts2.Core.Runs.RunManager.Instance.ActionQueueSynchronizer.CombatState == MegaCrit.Sts2.Core.Entities.Multiplayer.ActionSynchronizerCombatState.PlayPhase)) return ActionResult.Error("Not in play phase");

        var cardIndex = root.GetProperty("cardIndex").GetInt32();
        var player = LocalContext.GetMe(ctx.RunState.Players);
        var pcs = player.PlayerCombatState;
        if (pcs == null) return ActionResult.Error("No player combat state");

        var hand = pcs.Hand.Cards;
        if (cardIndex < 0 || cardIndex >= hand.Count)
            return ActionResult.Error($"Card index {cardIndex} out of range (hand size: {hand.Count})");

        var card = hand[cardIndex];
        if (!card.CanPlay())
            return ActionResult.Error($"Card '{card.Title}' cannot be played");

        var combatState = card.CombatState ?? card.Owner.Creature.CombatState;

        // Use the same alive-enemy list as serialization so indices match
        var aliveEnemies = combatState.Enemies.Where(e => e.IsAlive).ToList();

        Creature? target = null;
        if (card.TargetType == TargetType.AnyEnemy)
        {
            if (root.TryGetProperty("targetId", out var idProp))
            {
                // Stable target across repeated plays: enemy indices shift when one dies.
                var id = idProp.GetUInt32();
                target = aliveEnemies.FirstOrDefault(e => e.CombatId == id);
                if (target == null)
                    return ActionResult.Error("Target is gone");
            }
            else if (root.TryGetProperty("targetIndex", out var targetProp))
            {
                var targetIndex = targetProp.GetInt32();
                if (targetIndex < 0 || targetIndex >= aliveEnemies.Count)
                    return ActionResult.Error($"Target index {targetIndex} out of range (alive: {aliveEnemies.Count})");
                target = aliveEnemies[targetIndex];
            }
            else
            {
                target = aliveEnemies.FirstOrDefault();
            }
            if (target == null)
                return ActionResult.Error("No valid target available");
        }
        else if (card.TargetType == TargetType.AnyAlly || card.TargetType == TargetType.AnyPlayer)
        {
            var err = ResolvePlayerTarget(root, card.TargetType, card.Owner.Creature, combatState, out target);
            if (err != null) return ActionResult.Error(err);
        }

        var played = await GodotMainThread.RunAsync(() => card.TryManualPlay(target));
        if (!played)
            return ActionResult.Error($"Card '{card.Title}' play was rejected by the game");

        Plugin.Log($"Played card '{card.Title}'" + (target != null ? " targeting enemy" : ""));
        return ActionResult.Ok("Card played");
    }

    private string EndTurn(ContextInfo ctx)
    {
        var cm = CombatManager.Instance;
        if (cm == null) return ActionResult.Error("Not in combat");
        if (!(MegaCrit.Sts2.Core.Runs.RunManager.Instance.ActionQueueSynchronizer.CombatState == MegaCrit.Sts2.Core.Entities.Multiplayer.ActionSynchronizerCombatState.PlayPhase) || !cm.IsInProgress) return ActionResult.Error("Not in play phase");

        var player = LocalContext.GetMe(ctx.RunState.Players);
        if (cm.IsPlayerReadyToEndTurn(player))
            return ActionResult.Error("Turn already ended");

        var roundNumber = player.Creature.CombatState.RoundNumber;
        Callable.From(() =>
        {
            RunManager.Instance.ActionQueueSynchronizer.RequestEnqueue(
                new MegaCrit.Sts2.Core.GameActions.EndPlayerTurnAction(player, roundNumber));
        }).CallDeferred();

        Plugin.Log("Ended turn");
        return ActionResult.Ok("Turn ended");
    }

    private string UsePotion(JsonElement root, ContextInfo ctx)
    {
        var slot = root.GetProperty("slot").GetInt32();
        var player = LocalContext.GetMe(ctx.RunState.Players);

        var potions = player.PotionSlots;
        if (slot < 0 || slot >= potions.Count)
            return ActionResult.Error($"Potion slot {slot} out of range");

        var potion = potions[slot];
        if (potion == null)
            return ActionResult.Error($"No potion in slot {slot}");

        // Resolve target based on potion's target type
        Creature? target = null;
        var targetType = potion.TargetType;
        if (targetType == TargetType.AnyEnemy || targetType == TargetType.TargetedNoCreature)
        {
            var combatState = ctx.CombatState;
            if (combatState != null)
            {
                var aliveEnemies = combatState.Enemies.Where(e => e.IsAlive).ToList();
                if (root.TryGetProperty("targetIndex", out var targetProp))
                {
                    var targetIndex = targetProp.GetInt32();
                    if (targetIndex < 0 || targetIndex >= aliveEnemies.Count)
                        return ActionResult.Error($"Target index {targetIndex} out of range (alive: {aliveEnemies.Count})");
                    target = aliveEnemies[targetIndex];
                }
                else
                {
                    target = aliveEnemies.FirstOrDefault();
                }
                if (target == null)
                    return ActionResult.Error("No valid target for potion");
            }
        }
        else if ((targetType == TargetType.AnyAlly || targetType == TargetType.AnyPlayer) && ctx.CombatState != null)
        {
            var err = ResolvePlayerTarget(root, targetType, player.Creature, ctx.CombatState, out target);
            if (err != null) return ActionResult.Error(err);
        }
        else
        {
            // Self-targeting potions: game UI passes Owner.Creature
            target = player.Creature;
        }

        Callable.From(() => potion.EnqueueManualUse(target)).CallDeferred();
        Plugin.Log($"Used potion in slot {slot}");
        return ActionResult.Ok("Potion used");
    }

    // Serialization helpers

    /// <summary>Alive player creatures other than the local player, in a stable order.</summary>
    private static List<Creature> OtherPlayers(ICombatState combatState, Creature me) =>
        combatState.Allies.Where(c => c != null && c.IsAlive && c.IsPlayer && c != me).ToList();

    /// <summary>
    /// Resolves the target for AnyAlly / AnyPlayer cards and potions.
    /// "allyIndex" (or legacy "targetIndex") picks another player; "self": true picks yourself.
    /// Default: yourself for AnyPlayer, the first other player for AnyAlly.
    /// </summary>
    private static string? ResolvePlayerTarget(JsonElement root, TargetType type, Creature me, ICombatState combatState, out Creature? target)
    {
        target = null;
        var others = OtherPlayers(combatState, me);
        bool wantSelf = root.TryGetProperty("self", out var selfProp) && selfProp.ValueKind == JsonValueKind.True;
        int? idx = null;
        if (root.TryGetProperty("allyIndex", out var ap)) idx = ap.GetInt32();
        else if (root.TryGetProperty("targetIndex", out var tp)) idx = tp.GetInt32();

        if (wantSelf)
        {
            if (type == TargetType.AnyAlly) return "This can only target another player";
            target = me;
            return null;
        }
        if (idx != null)
        {
            if (idx < 0 || idx >= others.Count) return $"Ally index {idx} out of range (other players: {others.Count})";
            target = others[idx.Value];
            return null;
        }
        target = type == TargetType.AnyPlayer ? me : others.FirstOrDefault();
        return target == null ? "No other player to target" : null;
    }


    private static Dictionary<string, object> SerializeCardInHand(CardModel card, int index)
    {
        var result = new Dictionary<string, object>
        {
            ["index"] = index,
            ["name"] = card.Title,
            ["description"] = TextHelper.GetCardDescription(card),
            ["targetType"] = card.TargetType.ToString(),
            ["playable"] = card.CanPlay()
        };

        if (card.EnergyCost != null)
        {
            if (card.EnergyCost.CostsX)
                result["cost"] = "X";
            else
                result["cost"] = card.EnergyCost.GetWithModifiers(CostModifiers.All);
        }

        return result;
    }

    private static Dictionary<string, object> SerializeEnemy(Creature enemy, int index, CombatState combatState)
    {
        var result = new Dictionary<string, object>
        {
            ["index"] = index,
            ["id"] = enemy.CombatId ?? 0u,
            ["hp"] = enemy.CurrentHp,
            ["maxHp"] = enemy.MaxHp,
            ["block"] = enemy.Block,
            ["powers"] = SerializePowers(enemy.Powers)
        };

        var monster = enemy.Monster;
        if (monster != null)
        {
            result["name"] = TextHelper.SafeLocString(() => monster.Title);

            var intents = monster.NextMove?.Intents;
            if (intents != null && intents.Count > 0)
            {
                result["intents"] = intents.Select(intent =>
                {
                    var intentDict = new Dictionary<string, object>
                    {
                        ["type"] = intent.IntentType.ToString()
                    };

                    if (intent is AttackIntent attackIntent)
                    {
                        try
                        {
                            var allies = combatState.Creatures.Where(c => c.Player != null);
                            intentDict["damage"] = attackIntent.GetTotalDamage(allies, enemy);
                            if (attackIntent.Repeats > 1)
                                intentDict["hits"] = attackIntent.Repeats;
                        }
                        catch { }
                    }

                    return intentDict;
                }).ToList();
            }
        }

        return result;
    }

    private static List<Dictionary<string, object>> SerializePowers(IReadOnlyList<MegaCrit.Sts2.Core.Models.PowerModel> powers)
    {
        return powers.Select(p => new Dictionary<string, object>
        {
            ["name"] = TextHelper.SafeLocString(() => p.Title),
            ["amount"] = p.Amount,
            ["description"] = TextHelper.GetPowerDescription(p)
        }).ToList();
    }
}
