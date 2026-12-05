// Appended to AppDelegate.swift by configure-ios-scenes.py so the generated
// Xcode target compiles this class without manual project-file changes.
class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession,
               options connectionOptions: UIScene.ConnectionOptions) {
        // UIKit creates the window and Capacitor controller from Main.storyboard.
        guard scene is UIWindowScene else { return }
        // Keep legacy plugins that consult the app delegate's window compatible.
        (UIApplication.shared.delegate as? AppDelegate)?.window = window
        for context in connectionOptions.urlContexts { forward(context) }
        for activity in connectionOptions.userActivities { forward(activity) }
    }

    func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {
        for context in URLContexts { forward(context) }
    }

    func scene(_ scene: UIScene, continue userActivity: NSUserActivity) {
        forward(userActivity)
    }

    private func forward(_ context: UIOpenURLContext) {
        var options: [UIApplication.OpenURLOptionsKey: Any] = [
            .openInPlace: context.options.openInPlace
        ]
        if let source = context.options.sourceApplication { options[.sourceApplication] = source }
        if let annotation = context.options.annotation { options[.annotation] = annotation }
        _ = ApplicationDelegateProxy.shared.application(UIApplication.shared,
            open: context.url, options: options)
    }

    private func forward(_ activity: NSUserActivity) {
        _ = ApplicationDelegateProxy.shared.application(UIApplication.shared,
            continue: activity, restorationHandler: { _ in })
    }
}
