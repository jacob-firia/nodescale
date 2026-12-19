`firmware/build.sh <project> --require-margin` fails the build unless it measured the image and held the project's flash margin, so a margin of 0 or a check that never ran cannot pass quietly.
