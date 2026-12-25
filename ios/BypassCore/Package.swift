// swift-tools-version:5.7
import PackageDescription

let package = Package(
    name: "BypassCore",
    platforms: [.iOS(.v15), .macOS(.v12)],
    products: [.library(name: "BypassCore", targets: ["BypassCore"])],
    targets: [
        .target(name: "BypassCore"),
        .testTarget(name: "BypassCoreTests", dependencies: ["BypassCore"]),
    ]
)
