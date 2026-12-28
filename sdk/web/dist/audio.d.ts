/** Microphone in (16 kHz PCM for the server), speech out, and optional browser speech-to-text. */
export declare const WORKLET = "\nclass PgCapture extends AudioWorkletProcessor {\n  process(inputs) {\n    const ch = inputs[0] && inputs[0][0];\n    if (ch) this.port.postMessage(ch.slice(0));\n    return true;\n  }\n}\nregisterProcessor(\"pg-capture\", PgCapture);\n";
/** stop() was called while the microphone was still opening. */
export declare class MicStopped extends Error {
    name: string;
}
export declare class Mic {
    private onChunk;
    private worklet?;
    private ctx?;
    private stream?;
    private node?;
    private buffer;
    private opening?;
    private stops;
    private pos;
    muted: boolean;
    level: number;
    /** `worklet`: address of the capture script, where pages may not run one made on the spot. */
    constructor(onChunk: (pcm: ArrayBuffer) => void, worklet?: string | undefined);
    get running(): boolean;
    start(): Promise<void>;
    /** `stops`: how often stop() was called before. Once more, and this recording isn't wanted. */
    private open;
    stop(): void;
}
export declare class Voice {
    private lang?;
    constructor(lang?: string | undefined);
    get available(): boolean;
    get speaking(): boolean;
    say(text: string, rate?: number): Promise<void>;
    stop(): void;
}
/** The browser's own recognizer (Chrome/Edge): no server speech model needed. */
export declare function browserRecognizer(lang: string | undefined, onPartial: (t: string) => void): Promise<string>;
