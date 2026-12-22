# long-videos

Code for an automated long-form video pipeline: a Python pipeline that writes, voices and assembles 16:9 documentaries, with scenes rendered by [Remotion](https://www.remotion.dev) (React + Three.js) and [HyperFrames](https://github.com/heygen-com/hyperframes). It runs on GitHub Actions.

Setup notes, settings and history are kept privately.

## Credits

- **Libraries:** [librosa](https://librosa.org) (ISC) finds the beats the 3D shots' sound effects land on; [React Three Rapier](https://github.com/pmndrs/react-three-rapier) (MIT) runs the physics piles in `remotion/src/physics/Physics.tsx`.
- **Music:** Kevin MacLeod ([incompetech.com](https://incompetech.com)), CC BY 4.0, credited in each video's description. 38 tracks in five moods (documentary, tense, somber, wonder, epic), one folder each under `assets/music/`; a track's `.txt` is its credit line.
- **Fonts:** Anton, Archivo Black, Bebas Neue, Caveat, Courier Prime, Fjalla One, Inter and Patrick Hand, all SIL Open Font License.
- **Photos:** free-licensed images from Wikimedia Commons, Openverse and the Library of Congress, and stock photos from Pexels and Pixabay; those whose licence asks for a credit are credited in each video's description.
- **Archive film:** public-domain films from the Internet Archive, credited in each video's description.
- **Writing pass:** the [humanizer](https://github.com/blader/humanizer) skill, MIT licence (`longform/prompts/humanizer.LICENSE`).
- **Title and thumbnail rules:** partly after the [YouTube agent skill](https://github.com/Jakeschincariol/youtube-agent-skill) (yt-package and yt-script), MIT licence.
