# Security

**Please do not describe a security problem in a public Issue.** Use the "Report a vulnerability" button in the Security tab of the repository. Say what can happen, how to reproduce it, and the version. Never send an access key. Volunteer project: no delay is guaranteed.

What to report first: a purchase without a click, a key that leaks, another website or program that controls the Studio, access outside the project folder, a shared project that makes Claude do something.

Known limits:
- Access keys are kept in plain text in `.studio-ai`, readable by any program running under your account.
- Another program running under your account can read the secret of the running Studio. The Studio protects you from websites and other computers, not from a virus.
- Claude reads the texts and pictures of a project. A project received from someone else can try to influence it; money and access stay limited by the program.

Only the latest version is maintained.

---

**En français.** Ne décrivez pas un problème de sécurité dans une Issue publique : utilisez le bouton « Report a vulnerability » de l'onglet Security, sans jamais envoyer de clé d'accès. Seule la dernière version est entretenue, bénévolement et sans délai garanti.
