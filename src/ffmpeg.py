import asyncio

from pathlib import Path

from config import EncodingConfig, Asset

# Always scale avatar to 1024
AVATAR_SIZE = 1024


class FFmpeg:
    def __init__(self, config: EncodingConfig, asset_path: Path, render_path: Path):
        self.config = config
        self.asset_path = asset_path
        self.render_path = render_path
        self.render_path.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _build_filter_complex(fps_num: int, fps_den: int) -> str:
        # I had some issues with drift between layers without regenerating their timestamps
        fix_timestamps = f'settb=1/{fps_num},setpts=N*{fps_den}'

        filter_complex = [
            # Convert frame-rate and loop up to 256 frames for animated avatars
            f'[0:v]fps={fps_num}/{fps_den},loop=loop=-1:size=256:start=0,scale={AVATAR_SIZE}:{AVATAR_SIZE},format=rgba,{fix_timestamps}[avatar]',
            # UV map streams
            f'[1:v:0]{fix_timestamps}[x]',
            f'[1:v:1]{fix_timestamps}[y]',
            # Matte stream
            f'[1:v:2]{fix_timestamps}[matte]',
            # Background (original video) stream
            f'[1:v:3]{fix_timestamps}[background]',
            # Remap, i.e. map avatar pixels onto UV map
            '[avatar][x][y]remap[remapped]',
            # Apply matte to avatar layer
            '[remapped][matte]alphamerge[foreground]',
            # Finally: Compose foreground layer onto background and convert to yuv420p
            '[background][foreground]overlay=shortest=1,format=yuv420p[out]',
        ]

        return ";".join(filter_complex)

    def build_ffmpeg_cmd(self, avatar_path: Path, asset: Asset, output_path: Path) -> list[str]:
        filter_complex_cmd = self._build_filter_complex(asset.fps[0], asset.fps[1])

        # fmt: off
        cmd = [
            str(self.config.ffmpeg_path),
            '-y',
            # Shut logging up a bit
            '-hide_banner', '-loglevel', 'error',
            # Restrict filter threads
            '-filter_complex_threads', str(self.config.threads),
            # inputs, avatars first
            '-i', str(avatar_path.absolute()),
            # decoder thread limits need to be specified before each input
            '-threads', str(self.config.threads),
            '-i', str((self.asset_path / asset.file).absolute()),
            # Filter graph
            '-filter_complex', filter_complex_cmd,
            # Output settings: Map filter graph output, discard audio (if any), and set frame-rate
            '-map', '[out]', '-an', '-r', f'{asset.fps[0]}/{asset.fps[1]}',
            # Encoder settings
            '-c:v', self.config.encoder
        ]
        # fmt: on

        # Add encoder parameters
        for k, v in self.config.params.items():
            cmd.append(f'-{k}')
            cmd.append(str(v))

        # Final output parameters
        # fmt: off
        cmd.extend([
            # End when the shortest input ends, e.g. when an animated avatar is super long for some reason
            '-shortest',
            # 0 = infinite for AVIF
            '-loop', '0',
            # force AVIF in case there's no file extension
            '-f', 'avif', str(output_path.absolute())
        ])
        # fmt: on

        return cmd

    @staticmethod
    async def _render(cmd: list[str]):
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            _stdout, stderr_bytes = await asyncio.wait_for(process.communicate(), timeout=60)
        except BaseException as e:
            # kill process if it's still running
            if process.returncode is None:
                process.kill()
                await process.wait()
            # Let cancellations bubble up
            if isinstance(e, asyncio.CancelledError):
                raise

            raise Exception(f'Failed with exception: {e!r}')

        if process.returncode != 0:
            err_text = stderr_bytes.decode('utf-8', errors='replace').strip()
            raise Exception(f"Failed with non-zero exit code {process.returncode}: {err_text}")

    async def render(self, avatar_key: str, avatar_bytes: bytes, asset: Asset) -> Path:
        avatar_path = self.render_path / avatar_key
        output_path = self.render_path / f'{avatar_key}.avif'
        cmd = self.build_ffmpeg_cmd(avatar_path, asset, output_path)

        try:
            with open(avatar_path, 'wb') as f:
                f.write(avatar_bytes)

            await self._render(cmd)

            if not output_path.is_file() or output_path.stat().st_size == 0:
                raise Exception(f"Output file was empty!")
        except Exception as e:
            output_path.unlink(missing_ok=True)
            raise e
        finally:
            avatar_path.unlink(missing_ok=True)

        return output_path
