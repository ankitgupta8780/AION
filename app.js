document.addEventListener('DOMContentLoaded', () => {
    // Elements
    const micBtn = document.getElementById('mic-btn');
    const micIcon = document.getElementById('mic-icon');
    const spinnerIcon = document.getElementById('spinner-icon');
    const micHint = document.getElementById('mic-hint');
    const visualizer = document.getElementById('visualizer');
    const chatContainer = document.getElementById('chat-container');
    const welcomeScreen = document.getElementById('welcome-screen');
    const statusText = document.getElementById('status-text');
    const statusDot = document.querySelector('.status-dot');
    const toastContainer = document.getElementById('toast-container');
    const textForm = document.getElementById('text-form');
    const textInput = document.getElementById('text-input');
    const geminiOrb = document.getElementById('gemini-orb');

    // Auth Elements
    const authOverlay = document.getElementById('auth-overlay');
    const authForm = document.getElementById('auth-form');
    const authTitle = document.getElementById('auth-title');
    const authUsernameInput = document.getElementById('auth-username');
    const authPasswordInput = document.getElementById('auth-password');
    const authSubmitText = document.getElementById('auth-submit-text');
    const authSpinner = document.getElementById('auth-spinner');
    const authSwitchText = document.getElementById('auth-switch-text');
    const authSwitchBtn = document.getElementById('auth-switch-btn');
    const logoutBtn = document.getElementById('logout-btn');

    let currentAuthMode = 'login'; // 'login' or 'signup'
    
    // Check initial auth state
    function checkAuth() {
        const token = localStorage.getItem('aion_token');
        if (!token) {
            if (authOverlay) {
                authOverlay.classList.remove('hidden');
                authOverlay.style.opacity = '1';
            }
            if (logoutBtn) logoutBtn.classList.add('hidden');
        } else {
            hideAuthOverlay();
            if (logoutBtn) logoutBtn.classList.remove('hidden');
        }
    }

    function hideAuthOverlay() {
        if (!authOverlay) return;
        authOverlay.style.opacity = '0';
        setTimeout(() => {
            authOverlay.classList.add('hidden');
        }, 500);
    }
    
    // Auth Switch Logic
    if (authSwitchBtn) {
        authSwitchBtn.addEventListener('click', () => {
            if (currentAuthMode === 'login') {
                currentAuthMode = 'signup';
                authTitle.innerText = 'Create Account';
                authSubmitText.innerText = 'Sign Up';
                authSwitchText.innerText = 'Already have an account?';
                authSwitchBtn.innerText = 'Login';
            } else {
                currentAuthMode = 'login';
                authTitle.innerText = 'Welcome Back';
                authSubmitText.innerText = 'Login';
                authSwitchText.innerText = "Don't have an account?";
                authSwitchBtn.innerText = 'Sign up';
            }
        });
    }

    // Auth Form Submit
    if (authForm) {
        authForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = authUsernameInput.value.trim();
            const password = authPasswordInput.value.trim();
            if (!username || !password) return;

            authSubmitText.classList.add('hidden');
            authSpinner.classList.remove('hidden');

            try {
                const endpoint = currentAuthMode === 'login' ? '/api/login' : '/api/signup';
                const response = await fetch(endpoint, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ username, password })
                });

                const data = await response.json();
                
                if (!response.ok) {
                    showToast(data.message || 'Authentication failed', 'error');
                } else {
                    if (currentAuthMode === 'signup') {
                        showToast(data.message, 'info');
                        authSwitchBtn.click(); // auto switch to login
                        authPasswordInput.value = '';
                    } else {
                        // login success
                        showToast(`Welcome back, ${data.username}!`, 'info');
                        localStorage.setItem('aion_token', data.token);
                        localStorage.setItem('aion_user', data.username);
                        hideAuthOverlay();
                        logoutBtn.classList.remove('hidden');
                        authUsernameInput.value = '';
                        authPasswordInput.value = '';
                    }
                }
            } catch (error) {
                console.error('Auth error:', error);
                showToast('Network error during authentication', 'error');
            } finally {
                authSubmitText.classList.remove('hidden');
                authSpinner.classList.add('hidden');
            }
        });
    }

    // Logout
    if (logoutBtn) {
        logoutBtn.addEventListener('click', () => {
            localStorage.removeItem('aion_token');
            localStorage.removeItem('aion_user');
            if (authOverlay) {
                authOverlay.classList.remove('hidden');
                requestAnimationFrame(() => {
                    authOverlay.style.opacity = '1';
                });
            }
            logoutBtn.classList.add('hidden');
            showToast('Logged out successfully', 'info');
        });
    }

    // Run auth check on start
    checkAuth();

    // --- Web Speech API (Client-side, Quota-free) ---
    let isListening = false;
    let isProcessing = false;
    let isAutoRestart = false; // set to true if you want it to always listen
    const synth = window.speechSynthesis;
    
    // Check for browser support
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const recognition = SpeechRecognition ? new SpeechRecognition() : null;

    if (recognition) {
        recognition.continuous = false; // Auto-stop when the user finishes speaking
        recognition.interimResults = true; // IMPORTANT: Set to true so it doesn't freeze and gives real-time visual feedback
        recognition.lang = 'en-IN'; // Changed from 'en-US' to 'en-IN' to properly understand accents

        recognition.onstart = () => {
            isListening = true;
            updateUIState('listening');
            micHint.innerText = 'Listening... Speak now';
        };

        recognition.onresult = (event) => {
            let interimTranscript = '';
            let finalTranscript = '';

            for (let i = event.resultIndex; i < event.results.length; ++i) {
                if (event.results[i].isFinal) {
                    finalTranscript += event.results[i][0].transcript;
                } else {
                    interimTranscript += event.results[i][0].transcript;
                }
            }

            // Provide real-time UI feedback so user knows it is taking their voice
            if (interimTranscript) {
                micHint.innerText = `"${interimTranscript}"`;
            }

            if (finalTranscript) {
                // We got the final sentence
                micHint.innerText = 'Transcribing...';
                recognition.stop();
                handleUserVoiceInput(finalTranscript);
            }
        };

        recognition.onerror = (event) => {
            console.error('Speech recognition error:', event.error);
            if (event.error !== 'no-speech') {
                showToast("Microphone error: " + event.error, "error");
            }
            resetUIState();
        };

        recognition.onend = () => {
            if (isListening && !isProcessing) {
                resetUIState();
            }
        };

        micBtn.addEventListener('click', () => {
            if (isProcessing) return;

            if (isListening) {
                recognition.stop();
                resetUIState();
            } else {
                try {
                    micHint.innerText = 'Waking up microphone...';
                    recognition.start();
                } catch (e) {
                    console.error("Recognition already started or error:", e);
                }
            }
        });
    } else {
        micBtn.addEventListener('click', () => {
            showToast("Your browser does not support the Web Speech API natively. Please use Chrome or Edge.", "error");
        });
    }

    // Handle Text Input Submission
    if (textForm) {
        textForm.addEventListener('submit', (e) => {
            e.preventDefault();
            const text = textInput.value.trim();
            if (text && !isProcessing) {
                textInput.value = ''; // clear input
                handleUserVoiceInput(text);
            }
        });
    }

    // Handle the transcribed text
    async function handleUserVoiceInput(text) {
        isListening = false;
        isProcessing = true;
        updateUIState('processing');

        // Hide welcome screen if it's the first message
        if (welcomeScreen) {
            welcomeScreen.style.display = 'none';
        }

        // Add user message to UI
        appendMessage(text, 'user');

        try {
            // Send to backend
            const token = localStorage.getItem('aion_token');
            const response = await fetch('/api/command', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify({ command: text }),
            });

            if (response.status === 401) {
                showToast('Session expired. Please login again.', 'error');
                localStorage.removeItem('aion_token');
                checkAuth();
                throw new Error('Unauthorized');
            }

            if (!response.ok) {
                throw new Error('Network response was not ok');
            }

            const data = await response.json();
            
            // Add assistant response to UI
            appendMessage(data.message, 'assistant');
            
            // Speak the response
            if (data.speech) {
                speakText(data.speech);
            }

        } catch (error) {
            console.error('Error fetching from backend:', error);
            showToast('Failed to reach backend server.', 'error');
            appendMessage('Sorry, I encountered an error completing that request.', 'assistant', true);
            speakText("Sorry, I encountered an error.");
        } finally {
            if (isAutoRestart) {
                isProcessing = false;
                try {
                    recognition.start();
                } catch (e) {
                    resetUIState();
                }
            } else {
                resetUIState();
            }
        }
    }

    // Append a message to the chat container
    function appendMessage(text, sender, isError = false) {
        const msgDiv = document.createElement('div');
        msgDiv.className = `max-w-[85%] rounded-2xl p-4 sm:p-5 flex flex-col gap-1.5 z-10 transition-all ${
            sender === 'user' 
            ? 'bg-gradient-to-r from-violet-600 to-cyan-600 text-white self-end rounded-tr-sm shadow-[0_0_20px_rgba(139,92,246,0.3)]' 
            : isError 
                ? 'bg-red-900/40 border border-red-500/50 text-red-200 self-start rounded-tl-sm backdrop-blur-md shadow-[0_0_20px_rgba(239,68,68,0.2)]'
                : 'bg-[#131526]/80 backdrop-blur-xl border border-white/10 text-[#E2E8F0] self-start rounded-tl-sm shadow-[0_0_30px_rgba(0,0,0,0.8)]'
        }`;

        // Add small label
        const label = document.createElement('span');
        label.className = `text-[10px] font-bold uppercase tracking-widest ${
            sender === 'user' ? 'text-cyan-100/80' : isError ? 'text-red-400' : 'text-violet-400'
        }`;
        label.innerText = sender === 'user' ? 'You' : 'Aion';

        // Add content
        const content = document.createElement('p');
        content.className = 'text-[15px] sm:text-base leading-relaxed break-words';
        content.innerText = text;

        msgDiv.appendChild(label);
        msgDiv.appendChild(content);

        // Animation for entry
        msgDiv.style.opacity = '0';
        msgDiv.style.transform = 'translateY(10px) scale(0.98)';
        msgDiv.style.transition = 'all 0.3s cubic-bezier(0.2, 0, 0, 1)';
        
        chatContainer.appendChild(msgDiv);
        
        // Trigger reflow & animate
        setTimeout(() => {
            msgDiv.style.opacity = '1';
            msgDiv.style.transform = 'translateY(0) scale(1)';
            chatContainer.scrollTo({ top: chatContainer.scrollHeight, behavior: 'smooth' });
        }, 10);
    }

    // UI State Management
    function updateUIState(state) {
        // Reset classes
        micBtn.classList.remove('mic-listening', 'mic-processing');
        visualizer.classList.remove('opacity-100', 'visualizer-active');
        visualizer.classList.add('opacity-0');
        statusDot.className = 'w-2 h-2 rounded-full status-dot transition-colors duration-300';
        
        micIcon.classList.remove('hidden');
        spinnerIcon.classList.add('hidden');
        
        if (geminiOrb) geminiOrb.classList.remove('opacity-100', 'scale-110');

        if (state === 'listening') {
            if (geminiOrb) geminiOrb.classList.add('opacity-100');
            micBtn.classList.add('mic-listening');
            micIcon.classList.remove('fa-microphone');
            micIcon.classList.add('fa-microphone-lines'); // Animated looking mic
            micHint.innerText = 'Listening...';
            visualizer.classList.remove('opacity-0');
            visualizer.classList.add('opacity-100', 'visualizer-active');
            statusText.innerText = 'Listening...';
            statusDot.classList.add('bg-red-500', 'animate-pulse');
        } else if (state === 'processing') {
            if (geminiOrb) geminiOrb.classList.add('opacity-100', 'scale-110');
            micBtn.classList.add('mic-processing');
            micIcon.classList.add('hidden');
            spinnerIcon.classList.remove('hidden');
            micHint.innerText = 'Processing...';
            statusText.innerText = 'Processing...';
            statusDot.classList.add('bg-purple-500', 'animate-pulse');
        }
    }

    function resetUIState() {
        isListening = false;
        isProcessing = false;
        
        micBtn.classList.remove('mic-listening', 'mic-processing');
        micIcon.classList.remove('hidden', 'fa-microphone-lines');
        micIcon.classList.add('fa-microphone');
        spinnerIcon.classList.add('hidden');
        
        if (geminiOrb) geminiOrb.classList.remove('opacity-100', 'scale-110');
        
        visualizer.classList.remove('opacity-100', 'visualizer-active');
        visualizer.classList.add('opacity-0');
        
        micHint.innerText = 'Tap to speak';
        statusText.innerText = 'Ready';
        statusDot.className = 'w-2 h-2 rounded-full status-dot bg-green-500';
    }

    // Text to Speech
    function speakText(text) {
        if (!synth) return;
        
        // Cancel any ongoing speech
        if (synth.speaking) {
            synth.cancel();
        }

        const utterance = new SpeechSynthesisUtterance(text);
        
        // Try to find a good English voice
        const voices = synth.getVoices();
        const engVoices = voices.filter(v => v.lang.startsWith('en'));
        
        // Prefer a "Google" or highly rated female voice if available
        const preferredVoice = engVoices.find(v => 
            v.name.includes('Google UK English Female') || 
            v.name.includes('Microsoft Zira') || 
            v.name.includes('Google US English') ||
            v.name.includes('Natural')
        ) || engVoices[0];
        
        if (preferredVoice) {
            utterance.voice = preferredVoice;
        }
        
        utterance.rate = 1.0;
        utterance.pitch = 1.0;
        
        synth.speak(utterance);
    }

    // Load voices immediately (Browser quirk)
    if (synth && synth.onvoiceschanged !== undefined) {
        synth.onvoiceschanged = () => synth.getVoices();
    }

    // Toast Notification System
    function showToast(message, type = 'info') {
        const toast = document.createElement('div');
        toast.className = `px-4 py-3 rounded-xl shadow-lg border text-sm flex items-center gap-3 w-full toast-enter ${
            type === 'error' 
                ? 'bg-red-900/90 border-red-700 text-red-100' 
                : 'bg-gray-800 border-gray-700 text-gray-100'
        }`;
        
        const icon = document.createElement('i');
        icon.className = type === 'error' ? 'fa-solid fa-circle-exclamation text-red-400' : 'fa-solid fa-circle-info text-blue-400';
        
        const textContainer = document.createElement('span');
        textContainer.innerText = message;
        
        toast.appendChild(icon);
        toast.appendChild(textContainer);
        toastContainer.appendChild(toast);

        // Remove after 4 seconds
        setTimeout(() => {
            toast.classList.replace('toast-enter', 'toast-exit');
            setTimeout(() => {
                toast.remove();
            }, 300); // Wait for exit animation
        }, 4000);
    }
});
