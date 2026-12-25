import Foundation

/// Python çekirdeğindeki TARGETS ile aynı liste.
public enum Targets {
    public static let domains: [String] = [
        "discord.com", "discord.gg", "discordapp.com", "discordapp.net",
        "discord.media", "discordcdn.com", "discordstatus.com", "discordsays.com",
        "discord.dev", "dis.gd", "discord.co", "discord.new", "discord.gift", "discord.gifts",
        "roblox.com", "rbxcdn.com", "robloxlabs.com", "rbxtrk.com", "rbxinfra.net",
    ]
    /// Engel sayfası IP'leri (DoH yanıtında görülürse atılır).
    public static let blockIPs: Set<String> = ["195.175.254.2"]

    public static func isTarget(_ name: String) -> Bool {
        let n = name.trimmingCharacters(in: CharacterSet(charactersIn: ".")).lowercased()
        return domains.contains { n == $0 || n.hasSuffix("." + $0) }
    }
}
