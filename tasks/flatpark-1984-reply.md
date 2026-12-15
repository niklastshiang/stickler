# The owner's reply to jing2uo on flatpark/flatpark#1984

Posted by the owner on 2026-12-11. It was to be posted once release 18 is published (the archive is then a public release
asset). Owner, 2026-12-11: "schreib mir, wann ich posten kann. und gib mir dann nochmal den Text".

---

Thanks for merging, and for the suggestions! Release 18 is out, and they're in #2018:

- There's a Linux archive per Python now, `Stickler-18-x86_64-cp314.tar.gz`, built in the same CI run as the other files. App, all dependencies for 3.14 including PyYAML, uv and share/ in one tarball, about 42 MB (120 MB unpacked).
- When the GNOME runtime switches Python, I'll publish both archives for a release or two.
- The .dist-info folders and uv's licences are kept, in the archive and in the .deb.
- aarch64 will take a bit longer. Stickler has never run on ARM Linux and I want to check the models' environments there first.
- You're right about the size, the MetaInfo is correct: about 2.2 GB for the drums and 3.2 GB more for the piano. The 4 GB in the PR description was my mistake.

I also added the publish-action, and it brought v18 in right away (#2017). That build doesn't start, though: the 18 .deb moved a few wheels into a new folder the old launcher doesn't know about. #2018 fixes it by switching to the archive. Sorry for the trouble.
