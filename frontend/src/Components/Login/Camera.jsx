import React, { useEffect, useRef, useState } from 'react';

// Takes a photo with the voter's own camera (in the browser) and hands it back as a JPEG Blob.
const Camera = ({ photo, onCapture }) => {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const [active, setActive] = useState(false);
  const [error, setError] = useState('');
  const [preview, setPreview] = useState('');

  const stop = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setActive(false);
  };

  useEffect(() => stop, []);

  useEffect(() => {
    if (!photo) {
      setPreview('');
      return undefined;
    }
    const url = URL.createObjectURL(photo);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  const start = async () => {
    setError('');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      });
      streamRef.current = stream;
      setActive(true);
      onCapture(null);
      // Wait for the <video> element to render before attaching the stream
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          videoRef.current.play();
        }
      }, 0);
    } catch (e) {
      setError('Could not open the camera. Please allow camera access in your browser and try again.');
    }
  };

  const capture = () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);
    canvas.toBlob((blob) => {
      onCapture(blob);
      stop();
    }, 'image/jpeg', 0.9);
  };

  const box = { display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '10px', margin: '10px auto' };
  const frame = { width: '320px', maxWidth: '90vw', borderRadius: '10px', background: '#000' };
  const button = {
    padding: '10px 20px', borderRadius: '50px', border: 'none', cursor: 'pointer',
    background: '#3c009d', color: '#fff', fontSize: '15px', fontWeight: 600,
  };

  return (
    <div style={box}>
      {active && <video ref={videoRef} style={frame} playsInline muted />}
      {!active && preview && <img src={preview} alt="Your face" style={frame} />}
      {active ? (
        <button type="button" style={button} onClick={capture}>Capture photo</button>
      ) : (
        <button type="button" style={button} onClick={start}>
          {photo ? 'Retake face photo' : 'Open camera for face photo'}
        </button>
      )}
      {error && <div style={{ color: 'red', textAlign: 'center' }}>{error}</div>}
    </div>
  );
};

export default Camera;
