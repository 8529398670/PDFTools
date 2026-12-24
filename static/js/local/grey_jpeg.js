// A baseline JPEG encoder for grey pictures, for grayscale.js: qpdf reads
// JPEG but cannot write one, and a browser's canvas cannot write a grey one.
// The tables are the ones in the JPEG standard (T.81, annex K).
const GreyJpeg = ( () => {
  const ZIGZAG = [ 0 , 1 , 8 , 16 , 9 , 2 , 3 , 10 , 17 , 24 , 32 , 25 , 18 , 11 , 4 , 5 , 12 , 19 , 26 , 33 , 40 , 48 , 41 , 34 , 27 , 20 , 13 , 6 , 7 , 14 , 21 , 28 ,
    35 , 42 , 49 , 56 , 57 , 50 , 43 , 36 , 29 , 22 , 15 , 23 , 30 , 37 , 44 , 51 , 58 , 59 , 52 , 45 , 38 , 31 , 39 , 46 , 53 , 60 , 61 , 54 , 47 , 55 , 62 , 63 ];
  const LUMINANCE = [ 16 , 11 , 10 , 16 , 24 , 40 , 51 , 61 , 12 , 12 , 14 , 19 , 26 , 58 , 60 , 55 , 14 , 13 , 16 , 24 , 40 , 57 , 69 , 56 , 14 , 17 , 22 , 29 , 51 , 87 , 80 , 62 ,
    18 , 22 , 37 , 56 , 68 , 109 , 103 , 77 , 24 , 35 , 55 , 64 , 81 , 104 , 113 , 92 , 49 , 64 , 78 , 87 , 103 , 121 , 120 , 101 , 72 , 92 , 95 , 98 , 112 , 100 , 103 , 99 ];
  const DC_COUNTS = [ 0 , 1 , 5 , 1 , 1 , 1 , 1 , 1 , 1 , 0 , 0 , 0 , 0 , 0 , 0 , 0 ];
  const DC_VALUES = [ 0 , 1 , 2 , 3 , 4 , 5 , 6 , 7 , 8 , 9 , 10 , 11 ];
  const AC_COUNTS = [ 0 , 2 , 1 , 3 , 3 , 2 , 4 , 3 , 5 , 5 , 4 , 4 , 0 , 0 , 1 , 125 ];
  const AC_VALUES = ( "01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a"
    + "535455565758595a636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9ca"
    + "d2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9fa" ).match( /../g ).map( ( pair ) => parseInt( pair , 16 ) );

  // Each value's code and how many bits it is.
  function codes( counts , values ) {
    const table = [];
    let code = 0;
    let at = 0;
    counts.forEach( ( count , index ) => {
      for ( let i = 0 ; i < count ; i++ ) table[ values[ at++ ] ] = [ code++ , index + 1 ];
      code <<= 1;
    } );
    return table;
  }
  const DC = codes( DC_COUNTS , DC_VALUES );
  const AC = codes( AC_COUNTS , AC_VALUES );
  // COS[ u * 8 + x ]: one row of the cosine transform, scaled.
  const COS = Float32Array.from( { length: 64 } , ( _ , i ) => {
    const u = i >> 3;
    return ( u ? 0.5 : Math.SQRT1_2 / 2 ) * Math.cos( ( 2 * ( i & 7 ) + 1 ) * u * Math.PI / 16 );
  } );

  function encode( grey , width , height , quality ) {
    const scale = quality < 50 ? 5000 / quality : 200 - 2 * quality;
    const table = LUMINANCE.map( ( value ) => Math.max( 1 , Math.min( 255 , Math.floor( ( value * scale + 50 ) / 100 ) ) ) );
    let out = new Uint8Array( Math.max( 1024 , width * height >> 2 ) );
    let at = 0;
    let held = 0;
    let bits = 0;
    const byte = ( value ) => {
      if ( at === out.length ) {
        const larger = new Uint8Array( out.length * 2 );
        larger.set( out );
        out = larger;
      }
      out[ at++ ] = value;
    };
    const put = ( [ code , length ] ) => {
      for ( let i = length - 1 ; i >= 0 ; i-- ) {
        held = held << 1 | ( code >> i & 1 );
        if ( ++bits < 8 ) continue;
        byte( held );
        if ( held === 255 ) byte( 0 );
        held = bits = 0;
      }
    };
    const segment = ( marker , body ) => [ 255 , marker , body.length + 2 >> 8 , body.length + 2 & 255 , ...body ].forEach( byte );
    const size = ( value ) => 32 - Math.clz32( Math.abs( value ) );
    const amount = ( value , length ) => [ value < 0 ? value + ( 1 << length ) - 1 : value , length ];

    [ 255 , 0xd8 ].forEach( byte );
    segment( 0xe0 , [ 0x4a , 0x46 , 0x49 , 0x46 , 0 , 1 , 1 , 0 , 0 , 1 , 0 , 1 , 0 , 0 ] );
    segment( 0xdb , [ 0 , ...ZIGZAG.map( ( place ) => table[ place ] ) ] );
    segment( 0xc0 , [ 8 , height >> 8 , height & 255 , width >> 8 , width & 255 , 1 , 1 , 0x11 , 0 ] );
    segment( 0xc4 , [ 0 , ...DC_COUNTS , ...DC_VALUES ] );
    segment( 0xc4 , [ 0x10 , ...AC_COUNTS , ...AC_VALUES ] );
    segment( 0xda , [ 1 , 1 , 0 , 0 , 63 , 0 ] );

    const block = new Float32Array( 64 );
    const half = new Float32Array( 64 );
    const values = new Int32Array( 64 );
    let before = 0;
    for ( let top = 0 ; top < height ; top += 8 ) {
      for ( let left = 0 ; left < width ; left += 8 ) {
        for ( let y = 0 ; y < 8 ; y++ ) {
          // Past an edge the last row or column goes on.
          const row = Math.min( top + y , height - 1 ) * width;
          for ( let x = 0 ; x < 8 ; x++ ) block[ y * 8 + x ] = grey[ row + Math.min( left + x , width - 1 ) ] - 128;
        }
        for ( let y = 0 ; y < 8 ; y++ ) for ( let u = 0 ; u < 8 ; u++ ) {
          let sum = 0;
          for ( let x = 0 ; x < 8 ; x++ ) sum += block[ y * 8 + x ] * COS[ u * 8 + x ];
          half[ y * 8 + u ] = sum;
        }
        for ( let v = 0 ; v < 8 ; v++ ) for ( let u = 0 ; u < 8 ; u++ ) {
          let sum = 0;
          for ( let y = 0 ; y < 8 ; y++ ) sum += half[ y * 8 + u ] * COS[ v * 8 + y ];
          values[ v * 8 + u ] = Math.round( sum / table[ v * 8 + u ] );
        }
        const change = values[ 0 ] - before;
        before = values[ 0 ];
        const length = size( change );
        put( DC[ length ] );
        if ( length ) put( amount( change , length ) );
        let zeros = 0;
        for ( let i = 1 ; i < 64 ; i++ ) {
          const value = values[ ZIGZAG[ i ] ];
          if ( !value ) { zeros++; continue; }
          for ( ; zeros > 15 ; zeros -= 16 ) put( AC[ 0xf0 ] );
          const wide = size( value );
          put( AC[ zeros << 4 | wide ] );
          put( amount( value , wide ) );
          zeros = 0;
        }
        if ( zeros ) put( AC[ 0 ] );
      }
    }
    while ( bits ) put( [ 1 , 1 ] );
    [ 255 , 0xd9 ].forEach( byte );
    return out.slice( 0 , at );
  }

  return { encode };
} )();

if ( typeof module !== "undefined" && module.exports ) module.exports = { GreyJpeg };
