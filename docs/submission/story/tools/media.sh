#!/bin/bash
# Cut GIFs and stills for the Devpost story from the final videos.
set -e
V=~/Desktop/testninja_video_footage
O=/Users/maduriadithyavardhanreddy/Developer/atlassian-forge/docs/submission/story/media
gif(){ # name video start dur width fps [crop]
  local crop=${7:-}; local vf="fps=$6"; [ -n "$crop" ] && vf="crop=$crop,$vf"
  vf="$vf,scale=$5:-1:flags=lanczos"
  ffmpeg -v error -y -ss $3 -t $4 -i $V/$2.mp4 -vf "$vf,split[a][b];[a]palettegen=max_colors=200:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" $O/$1.gif
}
still(){ # name video time [crop]
  local vf="scale=1600:-1:flags=lanczos"; [ -n "${4:-}" ] && vf="crop=$4,$vf"
  ffmpeg -v error -y -ss $3 -i $V/$2.mp4 -frames:v 1 -vf "$vf" -q:v 3 $O/$1.jpg
}
gif g1-every-check-passes intro_s 2.8 8.2 820 12
gif g2-live-run p_1_s 46.5 12.5 900 8
gif g3-every-browser p_1_s 124.5 7.5 900 8
gif g4-two-phones p_2_s 72 18 900 8 "1760:1080:80:0"
gif g5-board-agent p_3_s 54 15 900 8
gif g6-mcp-agent p_3_s 113.5 11 900 8
gif g7-explorer p_4_s 71 9.5 900 8
still s01-pr-comment p_1_s 63.5
still s02-merge-check p_1_s 77
still s03-jira-panel p_1_s 86.5
still s04a-failure-analysis p_1_s 100
still s04b-api-check p_1_s 105.5
still s04c-likely-line p_1_s 109
still s04d-spec-drift p_1_s 115
still s05a-visual p_1_s 118
still s05b-accessibility p_1_s 121
still s06-countries p_1_s 148
still s07-all-clear p_1_s 163
still s08a-ai-spanish p_2_s 124
still s08b-ai-leak p_2_s 130
still s09a-rovo-assign p_2_s 151.5
still s09b-rovo-chat p_2_s 177
still s10-github-required p_2_s 43
still s11-criteria-drafted p_3_s 28
still s12-secure-form p_3_s 49
still s13a-check-on-app p_3_s 187
still s13b-byline p_3_s 196
still s14-activity-tab p_3_s 157
still s14b-network-500 p_3_s 79
still s15a-gaps p_4_s 103
still s15b-problems p_4_s 91
still s15c-app-map p_4_s 82
still s16a-reproduced p_4_s 151
still s16b-reply p_4_s 184
still s16c-internal-notes p_4_s 188
still s17-setup p_4_s 208
still s18-release-gate outro_s 25
still s19-rovo-tester outro_s 50
still s20-whole-sprint outro_s 55
still s21-approvals p_2_s 189
still s22-confluence-report p_1_s 172
