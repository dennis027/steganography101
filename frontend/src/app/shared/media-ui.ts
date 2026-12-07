export type Media = 'image' | 'audio' | 'video';

export interface MediaUi {
  noun: string;
  title: string;
  extractTitle: string;
  description: string;
  accept: string;
  coverLabel: string;
  coverHint: string;
  stegoLabel: string;
  maxBytes: number;
  defaultAlgorithm: string;
  output: string;
  embedRoute: string;
  extractRoute: string;
  damage: string;
}

/** Per-media wording and limits for the shared embed/extract pages (limits mirror the API). */
export const MEDIA_UI: Record<Media, MediaUi> = {
  image: {
    noun: 'image',
    title: 'Image Steganography',
    extractTitle: 'Image Extraction',
    description: 'Hide text or a file inside a lossless PNG/BMP cover. The original cover is preserved unchanged.',
    accept: 'image/png,image/bmp',
    coverLabel: 'Drop a PNG or BMP cover image',
    coverHint: 'Lossless formats only · max 40 MB',
    stegoLabel: 'Drop the stego PNG/BMP',
    maxBytes: 40 * 1048576,
    defaultAlgorithm: 'image.lsb.sequential.v1',
    output: 'PNG',
    embedRoute: '/stego/embed',
    extractRoute: '/stego/extract',
    damage: 'the image was re-encoded, resized or edited',
  },
  audio: {
    noun: 'audio',
    title: 'Audio Steganography',
    extractTitle: 'Audio Extraction',
    description: 'Hide text or a file in the sample LSBs of an uncompressed PCM WAV file. The original is preserved unchanged.',
    accept: 'audio/wav,audio/x-wav,audio/wave,.wav',
    coverLabel: 'Drop a PCM WAV cover',
    coverHint: '8/16/24/32-bit integer PCM · up to 10 min · max 128 MB',
    stegoLabel: 'Drop the stego WAV',
    maxBytes: 128 * 1048576,
    defaultAlgorithm: 'audio.wav.lsb.v1',
    output: 'WAV',
    embedRoute: '/stego/audio',
    extractRoute: '/stego/audio/extract',
    damage: 'the audio was converted to MP3/AAC, resampled, normalised or edited',
  },
  video: {
    noun: 'video',
    title: 'Video Steganography',
    extractTitle: 'Video Extraction',
    description: 'Hide text or a file in the RGB LSBs of every frame. Any input is decoded once; the output is lossless FFV1 in MKV, '
      + 'with audio copied unchanged. The original upload is preserved.',
    accept: 'video/x-matroska,video/webm,video/mp4,video/quicktime,video/x-msvideo,.mkv,.webm,.mp4,.mov,.avi',
    coverLabel: 'Drop an MKV, WebM, MP4, MOV or AVI cover',
    coverHint: 'Short clips · up to 30 million pixel-frames · max 64 MB',
    stegoLabel: 'Drop the stego MKV (FFV1)',
    maxBytes: 64 * 1048576,
    defaultAlgorithm: 'video.ffv1.lsb.v1',
    output: 'MKV',
    embedRoute: '/stego/video',
    extractRoute: '/stego/video/extract',
    damage: 'the video was re-encoded (H.264, VP9, a streaming site), trimmed or edited',
  },
};
